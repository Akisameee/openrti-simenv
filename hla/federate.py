from rti1516e import (
    FederateHandle,
    ObjectClassHandle,
    ObjectInstanceHandle,
    AttributeHandle,
    InteractionClassHandle,
    ParameterHandle,
    MessageRetractionHandle,
    RTIambassador,
    DELETE_OBJECTS
)
import sys
import signal
import logging
import multiprocessing
from multiprocessing.synchronize import Event as MPEvent
from pathlib import Path
from typing import Dict, Optional, Set, Tuple, Union, List, Type, Any, Callable, Literal, TypeVar, cast

from .object import HLAObject
from .interaction import HLAInteraction


def _federate_worker(cls: Type["HLAFederate"], args: Any, kwargs: Any) -> None:
    federate = None
    def _federate_resign():
        if federate:
            try:
                federate.resign()
                logging.info("Resigned from federation")
            except Exception:
                logging.exception("Error occurred while resigning from federation")
    try:
        federate = cls(*args, **kwargs)
        federate._run()
    except Exception:
        logging.exception("Error occurred while running federate")
    finally:
        _federate_resign()
        try:
            if federate:
                federate.cleanup()
        except Exception:
            logging.exception("Error occurred while cleaning federate resources")


DiscoverInstanceHandler = Callable[["HLAFederate", ObjectInstanceHandle, str], None]
RemoveInstanceHandler = Callable[["HLAFederate", ObjectInstanceHandle], None]
ReflectAttributesHandler = Callable[["HLAFederate", ObjectInstanceHandle, Dict[AttributeHandle, bytes]], None]
ProvideAttributesHandler = Callable[["HLAFederate", ObjectInstanceHandle, Dict[AttributeHandle, bytes]], None]
ReceiveInteractionHandler = Callable[[HLAInteraction, Optional[float]], None]
InteractionT = TypeVar("InteractionT", bound=HLAInteraction)

class HLAFederate:
    def __init__(
        self,
        name: str,
        rtinode_address: str,
    ):
        self.name = name
        self.rtinode_address = rtinode_address
        self.ambassador = RTIambassador()

        self.handle: FederateHandle = None
        self.handles: Dict[str, AttributeHandle] = {}

        self.time_regulating: bool = False
        self.time_constrained: bool = False

        self.time_granted: bool = False
        self.time: float = 0.0
        self.stop_event: Optional[MPEvent] = None

        self.sync_announced: bool = False
        self.sync_complete: bool = False

        self._instance_to_class: Dict[ObjectInstanceHandle, ObjectClassHandle] = {}
        self._discover_instance_handlers: Dict[ObjectClassHandle, DiscoverInstanceHandler] = {}
        self._remove_instance_handlers: Dict[ObjectClassHandle, RemoveInstanceHandler] = {}
        self._reflect_attributes_handlers: Dict[ObjectClassHandle, ReflectAttributesHandler] = {}
        self._provide_attributes_handlers: Dict[ObjectClassHandle, ProvideAttributesHandler] = {}
        self._receive_interaction_handlers: Dict[
            InteractionClassHandle,
            Tuple[Type[HLAInteraction], ReceiveInteractionHandler],
        ] = {}

        self._divestiture_if_wanted: Dict[ObjectInstanceHandle, Set[AttributeHandle]] = {}
        self._aquisition_if_available: Dict[ObjectInstanceHandle, Set[AttributeHandle]] = {}

    # --- Synchronization Callbacks ---
    def announceSynchronizationPoint(self, label: str, tag) -> None:
        logging.info("Received synchronization point announcement: %s", label)
        self.sync_announced = True

    def synchronizationPointRegistrationFailed(self, label: str, tag: str) -> None:
        logging.warning("Failed to register synchronization point: %s", label)

    def synchronizationPointRegistrationSucceeded(self, label: str) -> None:
        logging.info("Successfully registered synchronization point: %s", label)

    def federationSynchronized(self, label: str, failed) -> None:
        logging.info("Federation synchronized: %s", label)
        self.sync_complete = True

    def connectionLost(self, faultDescription: str) -> None:
        logging.error("connectionLost fault=%s", faultDescription)

    # --- Time Regulation Callbacks ---
    def timeRegulationEnabled(self, time: float) -> None:
        self.time_regulating = True
        self.time = time

    def timeConstrainedEnabled(self, time: float) -> None:
        self.time_constrained = True
        self.time = time

    def timeAdvanceGrant(self, time: float) -> None:
        self.time_granted = True
        self.time = time

    # --- Object Update Callbacks ---
    def discoverObjectInstance(
        self,
        theObject: ObjectInstanceHandle,
        theObjectClass: ObjectClassHandle,
        theObjectInstanceName: str,
        *args
    ) -> None:
        handler = self._discover_instance_handlers.get(theObjectClass)
        if handler is not None:
            self._instance_to_class[theObject] = theObjectClass
            handler(self, theObject, theObjectInstanceName)
        
    def removeObjectInstance(
        self,
        theObject: ObjectInstanceHandle,
        theUserSuppliedTag: List[bytes],
        sentOrder: int,
        theTime: Optional[float],
        receivedOrder: Optional[int],
        theHandle: Optional[MessageRetractionHandle],
        theRemoveInfo: Dict
    ) -> None:
        cls = self._instance_to_class.get(theObject)
        if cls is not None:
            handler = self._remove_instance_handlers.get(cls)
            if handler is not None:
                handler(self, theObject)

    def reflectAttributeValues(
        self,
        theObject: ObjectInstanceHandle,
        theAttributeValues: Dict[AttributeHandle, bytes],
        theUserSuppliedTag: List[bytes],
        sentOrder: int,
        theType: int,
        theTime: Optional[float],
        receivedOrder: Optional[int],
        theHandle: Optional[MessageRetractionHandle],
        theReflectInfo: Dict
    ) -> None:
        cls = self._instance_to_class.get(theObject)
        if cls is not None:
            handler = self._reflect_attributes_handlers.get(cls)
            if handler is not None:
                handler(self, theObject, theAttributeValues)
            else:
                logging.warning("[reflectAttributeValues] Unrecognizable Class: %s", cls)
        else:
            logging.warning("[reflectAttributeValues] Unrecognizable Instance: %s", theObject)

    def receiveInteraction(
        self,
        theInteraction: InteractionClassHandle,
        theParameterValues: Dict[ParameterHandle, bytes],
        theUserSuppliedTag: List[bytes],
        sentOrder: int,
        theType: int,
        theTime: Optional[float],
        receivedOrder: Optional[int],
        theHandle: Optional[MessageRetractionHandle],
        theReceiveInfo: Dict
    ) -> None:
        binding = self._receive_interaction_handlers.get(theInteraction)
        if binding is not None:
            interaction_cls, handler = binding
            handler(interaction_cls.from_attrs(theParameterValues), theTime)

    def provideAttributeValueUpdate(
        self,
        theObject: ObjectInstanceHandle,
        theAttributes: Set[AttributeHandle],
        theUserSuppliedTag: List[bytes]
    ) -> None:
        cls = self._instance_to_class.get(theObject)
        if cls is not None:
            handler = self._provide_attributes_handlers.get(cls)
            if handler is not None:
                handler(self, theObject, theAttributes)

    # --- Ownership Management Callbacks ---
    def informAttributeOwnership(
        self,
        theObject: ObjectInstanceHandle,
        theAttribute: AttributeHandle,
        theOwner: FederateHandle
    ) -> None:
        logging.info("The owner of %s(%s) is %s", theAttribute, theObject, theOwner)
    
    def requestAttributeOwnershipRelease(
        self,
        theObject: ObjectInstanceHandle,
        candidateAttributes: Set[AttributeHandle],
        theUserSuppliedTag: List[bytes]
    ) -> None:
        logging.debug("Requesting ownership release of %s(%s)", candidateAttributes, theObject)
        if theObject in self._divestiture_if_wanted:
            divesting_attributes = self._divestiture_if_wanted[theObject]
            releasing_attributes = divesting_attributes & candidateAttributes
            denied_attributes = candidateAttributes - divesting_attributes
            self._divestiture_if_wanted[theObject] -= releasing_attributes
            if releasing_attributes:
                self.ambassador.attributeOwnershipDivestitureIfWanted(theObject, releasing_attributes)
                logging.debug("Divesting ownership of %s(%s)", releasing_attributes, theObject)
            if denied_attributes:
                self.ambassador.attributeOwnershipReleaseDenied(theObject, denied_attributes)
    
    def requestAttributeOwnershipAssumption(
        self,
        theObject: ObjectInstanceHandle,
        offeredAttributes: Set[AttributeHandle],
        theUserSuppliedTag: List[bytes]
    ) -> None:
        logging.debug("Requesting ownership assumption of %s(%s)", offeredAttributes, theObject)
        if theObject in self._aquisition_if_available:
            aquiring_attributes = self._aquisition_if_available[theObject] & offeredAttributes
            # unavailable_attributes = offeredAttributes - aquiring_attributes
            self._aquisition_if_available[theObject] -= aquiring_attributes
            if aquiring_attributes:
                self.ambassador.attributeOwnershipAcquisitionIfAvailable(theObject, aquiring_attributes)

    def attributeOwnershipAcquisitionNotification(
        self,
        theObject: ObjectInstanceHandle,
        securedAttributes: Set[AttributeHandle],
        theUserSuppliedTag: List[bytes]
    ) -> None:
        logging.debug("Acquired ownership of %s(%s)", securedAttributes, theObject)

    def attributeOwnershipUnavailable(
        self,
        theObject: ObjectInstanceHandle,
        theAttributes: Set[AttributeHandle]
    ) -> None:
        logging.warning("Ownership of %s(%s) is unavailable", theAttributes, theObject)
    
    # --- Registery ---
    def register_class(
        self,
        hla_object_class: Type[HLAObject],
        publish: Optional[Union[str, Set[str]]] = None,
        subscribe: Optional[Union[str, Set[str]]] = None,
    ) -> None:
        if not issubclass(hla_object_class, HLAObject):
            raise TypeError("hla_object_class should be a subclass of HLAObject")
        hla_object_class.rti_register_class(self.ambassador, publish, subscribe)

    def register_instance(
        self,
        hla_object: HLAObject
    ) -> None:
        if not isinstance(hla_object, HLAObject):
            raise TypeError("hla_object should be an instance of HLAObject")
        hla_object._instance_handle = self.ambassador.registerObjectInstance(hla_object._handle)
        self._instance_to_class[hla_object._instance_handle] = hla_object._handle

    def delete_instance(
        self,
        hla_object: HLAObject,
        tag: Optional[bytes] = b""
    ) -> None:
        if not isinstance(hla_object, HLAObject):
            raise TypeError("hla_object should be an instance of HLAObject")
        self.ambassador.deleteObjectInstance(hla_object._instance_handle, tag)

    def register_interaction(
        self,
        hla_interaction_class: Type[HLAInteraction],
        publish: bool = True,
        subscribe: bool = True
    ) -> None:
        if not issubclass(hla_interaction_class, HLAInteraction):
            raise TypeError("hla_interaction_class should be a subclass of HLAInteraction")
        hla_interaction_class.rti_register_class(self.ambassador, publish, subscribe)

    # --- Bind Callbacks ---
    def bind_discover_instance(self, cls: Type[HLAObject], handler: DiscoverInstanceHandler) -> None:
        self._discover_instance_handlers[cls._handle] = handler

    def bind_remove_instance(self, cls: Type[HLAObject], handler: RemoveInstanceHandler) -> None:
        self._remove_instance_handlers[cls._handle] = handler

    def bind_reflect_attributes(self, cls: Type[HLAObject], handler: ReflectAttributesHandler) -> None:
        self._reflect_attributes_handlers[cls._handle] = handler

    def bind_provide_attributes(self, cls: Type[HLAObject], handler: ProvideAttributesHandler) -> None:
        self._provide_attributes_handlers[cls._handle] = handler

    def bind_receive_interaction(
        self,
        cls: Type[InteractionT],
        handler: Callable[[InteractionT, Optional[float]], None],
    ) -> None:
        self._receive_interaction_handlers[cls._handle] = (
            cls,
            cast(ReceiveInteractionHandler, handler),
        )

    # --- Python Interfaces ---
    def connect(self) -> None:
        self.ambassador.connect(self, "HLA_EVOKED", self.rtinode_address)

    def create_federation(self, federation_name: str, fom_path: Path) -> None:
        self.ambassador.createFederationExecution(federation_name, fom_path)

    def destroy_federation(self, federation_name: str) -> None:
        self.ambassador.destroyFederationExecution(federation_name)

    def join_federation(self, federation_name: str) -> FederateHandle:
        return self.ambassador.joinFederationExecution(self.name, federation_name)

    def resign(self) -> None:
        self.ambassador.resignFederationExecution(DELETE_OBJECTS)

    def cleanup(self) -> None:
        pass

    @property
    def logical_time(self) -> float:
        return self.ambassador.queryLogicalTime()

    @property
    def lookahead(self) -> float:
        return self.ambassador.queryLookahead()

    def register_sync_point(
        self,
        label: str,
        federates: Set[FederateHandle] = None,
    ) -> None:
        if federates is None:
            self.ambassador.registerFederationSynchronizationPoint(label, b"")
        else:
            self.ambassador.registerFederationSynchronizationPoint(label, b"", federates)

    def wait_sync_point(
        self,
        label: str,
        approx_min_time: float = 0.1
    ) -> None:
        while not self.sync_announced: self.ambassador.evokeCallback(approx_min_time)
        self.sync_announced = False
        self.ambassador.synchronizationPointAchieved(label)
        while not self.sync_complete: self.ambassador.evokeCallback(approx_min_time)
        self.sync_complete = False

    def time_advance(
        self,
        target_time: float,
        wait: bool = True,
        approx_min_time: float = 0.01
    ) -> None:
        self.time_granted = False
        self.ambassador.timeAdvanceRequest(target_time)
        if wait:
            while not self.time_granted and not self.should_stop:
                self.ambassador.evokeCallback(approx_min_time)

    def next_message_advance(
        self,
        target_time: float,
        wait: bool = True,
        approx_min_time: float = 0.01
    ) -> None:
        self.time_granted = False
        self.ambassador.nextMessageRequest(target_time)
        if wait:
            while not self.time_granted and not self.should_stop:
                self.ambassador.evokeCallback(approx_min_time)

    @property
    def should_stop(self) -> bool:
        return self.stop_event is not None and self.stop_event.is_set()

    def evoke_all_callbacks(self, approx_min_time: float = 0.0) -> None:
        while True:
            remaining = self.ambassador.evokeCallback(approx_min_time)
            if not remaining: break

    def enable_time_regulation(self, lookahead: float, approx_min_time: float = 0.01) -> None:
        self.ambassador.enableTimeRegulation(lookahead)
        while not self.time_regulating: self.ambassador.evokeCallback(approx_min_time)

    def enable_time_constrained(self, approx_min_time: float = 0.01) -> None:
        self.ambassador.enableTimeConstrained()
        while not self.time_constrained: self.ambassador.evokeCallback(approx_min_time)

    def divest_attr_ownership(
        self,
        instance: HLAObject,
        attributes: Union[str, Set[str], Set[AttributeHandle]],
        mode: Literal["unconditional", "if-wanted"] = "unconditional"
    ) -> None:
        attribute_handles = instance._attr_names_to_handles(attributes)
        if mode == "unconditional":
            self.ambassador.unconditionalAttributeOwnershipDivestiture(instance._instance_handle, attribute_handles)
        elif mode == "if-wanted":
            self._divestiture_if_wanted[instance._instance_handle] = attribute_handles
        else:
            raise ValueError(f"Invalid divestiture mode: {mode}")

    def aquire_attr_ownership(
        self,
        instance: HLAObject,
        attributes: Union[str, Set[str], Set[AttributeHandle]],
        mode: Literal["request", "if-available"] = "if-available",
        wait: bool = False,
        approx_min_time: float = 0.01
    ) -> None:
        attribute_handles = instance._attr_names_to_handles(attributes)
        if mode == "request":
            self.ambassador.attributeOwnershipAcquisition(instance._instance_handle, attribute_handles, b"")
        elif mode == "if-available":
            self._aquisition_if_available[instance._instance_handle] = attribute_handles
        else:
            raise ValueError(f"Invalid divestiture mode: {mode}")
        if wait:
            while not all(
                self.ambassador.isAttributeOwnedByFederate(instance._instance_handle, attr_handle)
                for attr_handle in attribute_handles
            ):
                self.ambassador.evokeCallback(approx_min_time)

    def wait_for_ownership(
        self,
        instance: HLAObject,
        attributes: Union[str, Set[str], Set[AttributeHandle]],
        approx_min_time: float = 0.01
    ) -> None:
        attribute_handles = instance._attr_names_to_handles(attributes)
        while not all(
            self.ambassador.isAttributeOwnedByFederate(instance._instance_handle, attr_handle)
            for attr_handle in attribute_handles
        ):
            self.ambassador.evokeCallback(approx_min_time)

    def send(
        self,
        hla_interaction: HLAInteraction,
        tag: Optional[bytes] = b"",
        target_time: Optional[float] = None
    ) -> Optional[MessageRetractionHandle]:
        if target_time is None:
            return self.ambassador.sendInteraction(hla_interaction._handle, hla_interaction.encode("*"), tag)
        else:
            return self.ambassador.sendInteraction(hla_interaction._handle, hla_interaction.encode("*"), tag, target_time)

    def _run(self, *args, **kwargs) -> None:
        raise NotImplementedError

    @classmethod
    def run(cls, *args: Any, **kwargs: Any) -> multiprocessing.Process:
        process = multiprocessing.Process(
            target=_federate_worker,
            args=(cls, args, kwargs),
            daemon=False,
            name=kwargs.get("name")
        )
        return process
