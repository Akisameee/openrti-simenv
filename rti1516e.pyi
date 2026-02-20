# OpenRTI Python 绑定的类型提示文件 (rti1516e.pyi)
# OpenRTI 版本: 0.10.0

from typing import (
    Any,
    Tuple,
    Union,
    List,
    Dict,
    Set,
    Optional,
    Protocol,
    Literal,
    Iterable,
    runtime_checkable,
    overload
)

class _Handle:
    def __init__(self) -> None:
        """构造一个无效句柄"""
        ...
    def isValid(self) -> bool: 
        """指示该句柄是否指向一个有效的 RTI 实体"""
        ...
    def encodedLength(self) -> int: 
        """返回该句柄编码后的字节长度"""
        ...
    def hash(self) -> int:
        """返回句柄的字符串表示 (通常用于日志或调试)"""
        ...
    def toString(self) -> str:
        """生成句柄的哈希值，对应 C++ 中的 hash() 方法。"""
        ...
    @overload
    def encode(self) -> bytes: 
        """将句柄编码为 bytes, 以便在联邦成员间传输"""
        ...
    @overload
    def encode(self, buffer: bytearray, offset: int = 0) -> int: 
        """将句柄编码到现有的缓冲区中, 返回编码后的长度"""
        ...
    def __eq__(self, other: Any) -> bool: ...
    def __ne__(self, other: Any) -> bool: ...
    def __lt__(self, other: Any) -> bool: ...
    def __hash__(self) -> int: ...

class AttributeHandle(_Handle): ...

class DimensionHandle(_Handle): ...

class AlreadyConnected:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class AsynchronousDeliveryAlreadyDisabled:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class AsynchronousDeliveryAlreadyEnabled:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class AttributeAcquisitionWasNotCanceled:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class AttributeAcquisitionWasNotRequested:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class AttributeAlreadyBeingAcquired:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class AttributeAlreadyBeingChanged:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class AttributeAlreadyBeingDivested:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class AttributeAlreadyOwned:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class AttributeDivestitureWasNotRequested:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class AttributeNotDefined:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class AttributeNotOwned:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class AttributeNotPublished:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class AttributeNotRecognized:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class AttributeNotSubscribed:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class AttributeRelevanceAdvisorySwitchIsOff:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class AttributeRelevanceAdvisorySwitchIsOn:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class AttributeScopeAdvisorySwitchIsOff:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class AttributeScopeAdvisorySwitchIsOn:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

BEST_EFFORT: int
class BadInitializationParameter:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

CANCEL_PENDING_OWNERSHIP_ACQUISITIONS: int
CANCEL_THEN_DELETE_THEN_DIVEST: int
class CallNotAllowedFromWithinCallback:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class ConnectionFailed:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class CouldNotCreateLogicalTimeFactory:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class CouldNotDecode:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class CouldNotDiscover:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class CouldNotEncode:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class CouldNotInitiateRestore:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class CouldNotOpenFDD:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class CouldNotOpenMIM:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

DATA_DISTRIBUTION_MANAGEMENT: int
DECLARATION_MANAGEMENT: int
DELETE_OBJECTS: int
DELETE_OBJECTS_THEN_DIVEST: int
class DeletePrivilegeNotHeld:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class DesignatorIsHLAstandardMIM:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class ErrorReadingFDD:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class ErrorReadingMIM:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class Exception:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

FEDERATE_INSTRUCTED_TO_SAVE: int
FEDERATE_PREPARED_TO_RESTORE: int
FEDERATE_REPORTED_FAILURE_DURING_RESTORE: int
FEDERATE_REPORTED_FAILURE_DURING_SAVE: int
FEDERATE_RESIGNED_DURING_RESTORE: int
FEDERATE_RESIGNED_DURING_SAVE: int
FEDERATE_RESTORE_REQUEST_PENDING: int
FEDERATE_RESTORING: int
FEDERATE_SAVING: int
FEDERATE_WAITING_FOR_FEDERATION_TO_RESTORE: int
FEDERATE_WAITING_FOR_FEDERATION_TO_SAVE: int
FEDERATE_WAITING_FOR_RESTORE_TO_BEGIN: int
FEDERATION_MANAGEMENT: int
class FederateAlreadyExecutionMember:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class FederateHandle:
    def encode(self, *args, **kwargs) -> Any: ...
    def isValid(self, *args, **kwargs) -> Any: ...

class FederateHandleNotKnown:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class FederateHasNotBegunSave:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class FederateInternalError:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class FederateIsExecutionMember:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class FederateNameAlreadyInUse:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class FederateNotExecutionMember:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class FederateOwnsAttributes:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class FederateServiceInvocationsAreBeingReportedViaMOM:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class FederateUnableToUseTime:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class FederatesCurrentlyJoined:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class FederationExecutionAlreadyExists:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class FederationExecutionDoesNotExist:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class IllegalName:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class IllegalTimeArithmetic:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InTimeAdvancingState:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InconsistentFDD:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InteractionClassAlreadyBeingChanged:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InteractionClassHandle:
    def encode(self, *args, **kwargs) -> Any: ...
    def isValid(self, *args, **kwargs) -> Any: ...

class InteractionClassNotDefined:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InteractionClassNotPublished:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InteractionClassNotRecognized:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InteractionClassNotSubscribed:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InteractionParameterNotDefined:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InteractionParameterNotRecognized:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InteractionRelevanceAdvisorySwitchIsOff:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InteractionRelevanceAdvisorySwitchIsOn:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InternalError:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InvalidAttributeHandle:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InvalidDimensionHandle:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InvalidFederateHandle:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InvalidInteractionClassHandle:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InvalidLocalSettingsDesignator:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InvalidLogicalTime:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InvalidLogicalTimeInterval:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InvalidLookahead:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InvalidMessageRetractionHandle:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InvalidObjectClassHandle:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InvalidOrderName:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InvalidOrderType:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InvalidParameterHandle:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InvalidRangeBound:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InvalidRegion:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InvalidRegionContext:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InvalidResignAction:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InvalidServiceGroup:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InvalidTransportationName:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InvalidTransportationType:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class InvalidUpdateRateDesignator:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class JoinedFederateIsNotInTimeAdvancingState:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class LogicalTimeAlreadyPassed:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class MessageCanNoLongerBeRetracted:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class MessageRetractionHandle:
    def encode(self, *args, **kwargs) -> Any: ...
    def isValid(self, *args, **kwargs) -> Any: ...

NO_ACTION: int
NO_RESTORE_IN_PROGRESS: int
NO_SAVE_IN_PROGRESS: int
class NameNotFound:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class NameSetWasEmpty:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class NoAcquisitionPending:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class NoRequestToEnableTimeConstrainedWasPending:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class NoRequestToEnableTimeRegulationWasPending:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class NotConnected:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

OBJECT_MANAGEMENT: int
OWNERSHIP_MANAGEMENT: int
class ObjectClassHandle:
    def encode(self, *args, **kwargs) -> Any: ...
    def isValid(self, *args, **kwargs) -> Any: ...

class ObjectClassNotDefined:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class ObjectClassNotKnown:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class ObjectClassNotPublished:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class ObjectClassRelevanceAdvisorySwitchIsOff:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class ObjectClassRelevanceAdvisorySwitchIsOn:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class ObjectInstanceHandle:
    def encode(self, *args, **kwargs) -> Any: ...
    def isValid(self, *args, **kwargs) -> Any: ...

class ObjectInstanceNameInUse:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class ObjectInstanceNameNotReserved:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class ObjectInstanceNotKnown:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class OwnershipAcquisitionPending:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class ParameterHandle:
    def encode(self, *args, **kwargs) -> Any: ...
    def isValid(self, *args, **kwargs) -> Any: ...

RECEIVE: int
RELIABLE: int
RTI_DETECTED_FAILURE_DURING_RESTORE: int
RTI_DETECTED_FAILURE_DURING_SAVE: int
RTI_UNABLE_TO_RESTORE: int
RTI_UNABLE_TO_SAVE: int

@runtime_checkable
class FederateAmbassador(Protocol):
    def reflectAttributeValues(
        self,
        theObject: ObjectInstanceHandle,
        theAttributes: Dict[AttributeHandle, bytearray],
        userSuppliedTag: bytearray,
        sentOrder: int,
        transportationType: int,
        theTime: Optional[Any],
        receivedOrder: Optional[int],
        retractionHandle: Optional[MessageRetractionHandle],
        supplementalInfo: Dict[str, Any]
    ) -> None:
        """
        反映属性值的回调方法.
        
        :param theObject: 对象实例句柄
        :param theAttributes: 属性字典 {AttributeHandle: bytes}
        :param userSuppliedTag: 用户标签
        :param sentOrder: 发送排序 (OrderType)
        :param transportationType: 传输类型 (TransportationType)
        :param theTime: 逻辑时间 (None 或 LogicalTime)
        :param receivedOrder: 接收排序
        :param retractionHandle: 撤回句柄
        :param supplementalInfo: 补充信息字典

        :return: None
        """
        ...

class RTIambassador:
    TransportationType = Union[Literal[0, 1], Literal["BEST_EFFORT", "RELIABLE"]]
    OrderType = Union[Literal[1, 2], Literal["TIMESTAMP", "RECEIVE"]]
    ServiceGroupStringLiteral = Literal[
        "FEDERATION_MANAGEMENT",
        "DECLARATION_MANAGEMENT",
        "OBJECT_MANAGEMENT",
        "OWNERSHIP_MANAGEMENT",
        "TIME_MANAGEMENT",
        "DATA_DISTRIBUTION_MANAGEMENT",
        "SUPPORT_SERVICES"
    ]
    ServiceGroup = Union[ServiceGroupStringLiteral, int]
    def abortFederationRestore(self) -> None:
        """
        中止当前的联邦恢复操作.

        请求 RTI 立即停止当前正在进行的联邦恢复流程.

        :raises RestoreNotInProgress: 当前没有正在进行的联邦恢复
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误

        :return: None
        """
        ...
    def abortFederationSave(self) -> None:
        """
        中止当前的联邦保存操作.

        该方法请求 RTI 停止当前正在进行的联邦保存流程.

        :raises SaveNotInProgress: 当前没有正在进行的联邦保存
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误

        :return: None
        """
        ...
    def associateRegionsForUpdates(
        self, 
        theObject: ObjectInstanceHandle, 
        theAttributeRegionPairs: List[Tuple[Iterable[AttributeHandle], Iterable[RegionHandle]]]
    ) -> None:
        """
        为对象属性关联更新区域。

        将指定的属性与 DDM 区域绑定。绑定后，该属性的后续更新（updateAttributeValues）
        将只发送给那些订阅区域与这些新关联区域有重叠的联邦成员。

        :param theObject: 目标对象实例句柄。
        :param theAttributeRegionPairs: 属性组与区域组的映射关系列表。
        :return: None

        :raises InvalidRegionContext: 区域维度与属性所在的路由空间不匹配。
        :raises RegionNotCreatedByThisFederate: 引用了非本地创建的区域。
        :raises InvalidRegion: 区域句柄无效。
        :raises AttributeNotDefined: 属性句柄无效。
        :raises ObjectInstanceNotKnown: 对象实例不存在。
        :raises SaveNotInProgress: 当前没有正在进行的联邦保存
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误
        """
        ...
    def attributeOwnershipAcquisition(
        self, 
        theObject: ObjectInstanceHandle, 
        theAttributes: Set[AttributeHandle], 
        userTag: bytes
    ) -> None:
        """
        请求获取属性所有权.

        告知 RTI 当前成员想要获得指定对象实例属性的控制权.
        获取过程通常是异步的，成功后将通过 FederateAmbassador.attributeOwnershipAcquisitionNotification 通知.

        :param theObject: 对象实例句柄.
        :param theAttributes: 想要获取所有权的属性句柄集合.
        :param userTag: 用户定义的元数据（字节流）.

        :return: None

        :raises AttributeNotPublished: 想要获取的属性未被当前成员发布.
        :raises ObjectClassNotPublished: 该对象类未被当前成员发布.
        :raises FederateOwnsAttributes: 当前成员已经拥有了这些属性.
        :raises AttributeNotDefined: 属性句柄无效.
        :raises ObjectInstanceNotKnown: 对象实例不存在.
        :raises SaveInProgress: 正在进行保存过程.
        :raises RestoreInProgress: 正在进行恢复过程.
        :raises FederateNotExecutionMember: 联邦成员不是执行成员.
        :raises NotConnected: 联邦成员未连接.
        :raises RTIinternalError: RTI 内部错误.
        """
        ...
    def attributeOwnershipAcquisitionIfAvailable(
        self, 
        theObject: ObjectInstanceHandle, 
        theAttributes: Set[AttributeHandle]
    ) -> None:
        """
        如果属性可用，则请求获取所有权.

        仅针对当前未被任何联邦成员拥有的属性发起获取请求。
        如果属性当前已被他人拥有且未发起放弃流程，该请求通常不会触发交接协商。

        :param theObject: 对象实例句柄.
        :param theAttributes: 想要获取的属性句柄集合.

        :return: None

        :raises AttributeAlreadyBeingAcquired: 属性正处于另一个获取流程中.
        :raises AttributeNotPublished: 属性未被当前成员发布.
        :raises ObjectClassNotPublished: 对象类未被当前成员发布.
        :raises FederateOwnsAttributes: 当前成员已经拥有这些属性.
        :raises AttributeNotDefined: 属性句柄无效.
        :raises ObjectInstanceNotKnown: 对象实例不存在.
        :raises SaveInProgress: 正在进行保存过程.
        :raises RestoreInProgress: 正在进行恢复过程.
        :raises FederateNotExecutionMember: 联邦成员不是执行成员.
        :raises NotConnected: 联邦成员未连接.
        :raises RTIinternalError: RTI 内部错误.
        """
        ...
    def attributeOwnershipDivestitureIfWanted(
        self, 
        theObject: ObjectInstanceHandle, 
        theAttributes: Set[AttributeHandle]
    ) -> Set[AttributeHandle]:
        """
        如果有人请求，则放弃属性所有权.

        检查指定的属性中，哪些当前正有其他联邦成员在请求获取。
        如果有，则立即将这些属性的所有权移交给请求者。

        :param theObject: 对象实例句柄.
        :param theAttributes: 愿意放弃的所有权属性句柄集合.

        :return: 实际成功转移（被他人接管）的属性句柄集合.

        :raises AttributeNotOwned: 当前成员并不拥有这些属性.
        :raises AttributeNotDefined: 属性句柄无效.
        :raises ObjectInstanceNotKnown: 对象实例不存在.
        :raises SaveInProgress: 正在进行保存过程.
        :raises RestoreInProgress: 正在进行恢复过程.
        :raises FederateNotExecutionMember: 联邦成员不是执行成员.
        :raises NotConnected: 联邦成员未连接.
        :raises RTIinternalError: RTI 内部错误.
        """
        ...
    def attributeOwnershipReleaseDenied(
        self, 
        theObject: ObjectInstanceHandle, 
        theAttributes: Set[AttributeHandle]
    ) -> None:
        """
        拒绝释放属性所有权.

        作为对 RTI 'requestAttributeOwnershipRelease' 回调的响应，
        告知 RTI 当前成员拒绝交出指定属性的所有权。

        :param theObject: 对象实例句柄.
        :param theAttributes: 拒绝释放的所有权属性句柄集合.

        :return: None

        :raises AttributeNotOwned: 当前成员并不拥有这些属性.
        :raises AttributeNotDefined: 属性句柄无效.
        :raises ObjectInstanceNotKnown: 对象实例不存在.
        :raises SaveInProgress: 正在进行保存过程.
        :raises RestoreInProgress: 正在进行恢复过程.
        :raises FederateNotExecutionMember: 联邦成员不是执行成员.
        :raises NotConnected: 联邦成员未连接.
        :raises RTIinternalError: RTI 内部错误.
        """
        ...
    def cancelAttributeOwnershipAcquisition(
        self, 
        theObject: ObjectInstanceHandle, 
        theAttributes: Set[AttributeHandle]
    ) -> None:
        """
        取消属性所有权获取请求.

        撤回之前发出的获取属性所有权的请求。

        :param theObject: 对象实例句柄.
        :param theAttributes: 想要取消获取请求的属性句柄集合.

        :return: None

        :raises AttributeAcquisitionWasNotRequested: 这些属性之前并未发起过获取请求.
        :raises AttributeAlreadyOwned: 当前成员已经拥有了这些属性（获取已完成，无法取消）.
        :raises AttributeNotDefined: 属性句柄无效.
        :raises ObjectInstanceNotKnown: 对象实例不存在.
        :raises SaveInProgress: 正在进行保存过程.
        :raises RestoreInProgress: 正在进行恢复过程.
        :raises FederateNotExecutionMember: 联邦成员不是执行成员.
        :raises NotConnected: 联邦成员未连接.
        :raises RTIinternalError: RTI 内部错误.
        """
        ...
    def cancelNegotiatedAttributeOwnershipDivestiture(
        self, 
        theObject: ObjectInstanceHandle, 
        theAttributes: Set[AttributeHandle]
    ) -> None:
        """
        取消协商式属性所有权放弃请求.

        撤回之前发出的放弃属性所有权的请求。只有在所有权尚未真正转移给其他成员时，
        此操作才有效。

        :param theObject: 对象实例句柄.
        :param theAttributes: 想要取消放弃请求的属性句柄集合.

        :return: None

        :raises AttributeDivestitureWasNotRequested: 这些属性之前并未发起过放弃请求.
        :raises AttributeNotOwned: 当前成员并不拥有这些属性.
        :raises AttributeNotDefined: 属性句柄无效.
        :raises ObjectInstanceNotKnown: 对象实例不存在.
        :raises SaveInProgress: 正在进行保存过程.
        :raises RestoreInProgress: 正在进行恢复过程.
        :raises FederateNotExecutionMember: 联邦成员不是执行成员.
        :raises NotConnected: 联邦成员未连接.
        :raises RTIinternalError: RTI 内部错误.
        """
        ...
    def changeAttributeOrderType(
        self, 
        theObject: ObjectInstanceHandle, 
        theAttributes: Set[AttributeHandle], 
        theType: OrderType
    ) -> None:
        """
        修改对象属性的排序类型.

        允许拥有该属性所有权的成员更改其发送更新时使用的排序协议。
        通常在“实时模式（RO）”与“逻辑时间同步模式（TSO）”之间切换时使用。

        :param theObject: 对象实例句柄.
        :param theAttributes: 需要修改的属性句柄集合.
        :param theType: 目标排序类型 (例如 OrderType.TIMESTAMP 或 OrderType.RECEIVE).

        :return: None

        :raises AttributeNotOwned: 当前成员不拥有其中某些属性的所有权（只有拥有者能改类型）.
        :raises AttributeNotDefined: 属性句柄无效.
        :raises ObjectInstanceNotKnown: 对象实例不存在.
        :raises SaveInProgress: 正在进行保存过程.
        :raises RestoreInProgress: 正在进行恢复过程.
        :raises FederateNotExecutionMember: 联邦成员不是执行成员.
        :raises NotConnected: 联邦成员未连接.
        :raises RTIinternalError: RTI 内部错误.
        """
        ...
    def changeInteractionOrderType(
        self, 
        theSelectedInteraction: InteractionClassHandle, 
        theType: OrderType
    ) -> None:
        """
        修改交互类的排序类型.

        允许联邦成员更改其发送该类交互时使用的排序协议（TSO 或 RO）。

        :param theSelectedInteraction: 交互类句柄.
        :param theType: 排序类型。
                        支持整数（如 1 代表 TIMESTAMP）
                        或字符串（"TIMESTAMP" 或 "RECEIVE"）。
                        根据底层逻辑，非 "TIMESTAMP" 即默认为 "RECEIVE"。

        :return: None

        :raises InteractionClassNotPublished: 联邦成员没有发布该交互类（只有发布者能改类型）.
        :raises InteractionClassNotDefined: 交互类句柄无效.
        :raises SaveInProgress: 正在进行保存过程.
        :raises RestoreInProgress: 正在进行恢复过程.
        :raises FederateNotExecutionMember: 联邦成员不是执行成员.
        :raises NotConnected: 联邦成员未连接.
        :raises RTIinternalError: RTI 内部错误.
        """
        ...
    def commitRegionModifications(self, regions: Iterable[RegionHandle]) -> None:
        """
        提交对一个或多个区域的修改。

        当你使用 setRange 修改了区域的维度范围后，必须调用此方法，
        RTI 才会更新其内部的过滤逻辑。这会导致 RTI 重新计算发布者和订阅者之间的
        重叠情况，并可能引发新实体的发现（discoverObjectInstance）
        或实体的从属取消（removeObjectInstance）。

        :param regions: 需要提交修改的区域句柄集合 (例如 [region_handle1, ...])。
        :return: None

        :raises RegionNotCreatedByThisFederate: 试图提交一个不由当前成员创建的区域。
        :raises InvalidRegion: 区域句柄无效。
        :raises SaveInProgress: 正在进行状态保存。
        :raises RestoreInProgress: 正在进行状态恢复。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 联邦成员未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def confirmDivestiture(
        self, 
        theObject: ObjectInstanceHandle, 
        theAttributes: Set[AttributeHandle], 
        userTag: bytes
    ) -> None:
        """
        确认放弃属性所有权.

        响应 RTI 的请求，确认将指定属性的所有权转移给正在请求的联邦成员.

        :param theObject: 对象实例句柄.
        :param theAttributes: 确认转让的属性句柄集合.
        :param userTag: 用户定义的元数据（字节流）.

        :return: None

        :raises NoAcquisitionPending: 没有正在进行的获取请求.
        :raises AttributeDivestitureWasNotRequested: 这些属性之前并未请求放弃.
        :raises AttributeNotOwned: 当前成员不拥有这些属性.
        :raises AttributeNotDefined: 属性句柄无效.
        :raises ObjectInstanceNotKnown: 对象实例不存在.
        :raises SaveInProgress: 正在进行保存过程.
        :raises RestoreInProgress: 正在进行恢复过程.
        :raises FederateNotExecutionMember: 联邦成员不是执行成员.
        :raises NotConnected: 联邦成员未连接.
        :raises RTIinternalError: RTI 内部错误.
        """
        ...
    def connect(
        self,
        federateAmbassador: Any,
        callbackModel: Literal["HLA_IMMEDIATE", "HLA_EVOKED"],
        localSettingsDesignator: str = ""
    ) -> None:
        """
        连接到 RTI.

        :param federateAmbassador: 包含回调方法的 Python 对象实例
        :param callbackModel: "HLA_IMMEDIATE" 或 "HLA_EVOKED"
        :param localSettingsDesignator: 连接字符串，例如 "crcAddress=localhost:8000"

        :raises ConnectionFailed: 连接失败
        :raises InvalidLocalSettingsDesignator: 无效的本地设置指示符
        :raises UnsupportedCallbackModel: 不支持的回调模型
        :raises AlreadyConnected: 联邦成员已经连接
        :raises CallNotAllowedFromWithinCallback: 在回调函数内部尝试调用此方法
        :raises RTIinternalError: RTI 内部发生错误

        :return: None
        """
        ...
    def createFederationExecution(
        self,
        federationExecutionName: str,
        fomModuleList: Union[str, List[str]],
        logicalTimeImplementationName: Literal["HLAfloat64Time", "HLAinteger64Time"] = "HLAfloat64Time"
    ) -> None:
        """
        创建联邦执行.

        :param federationExecutionName: 联邦执行的名称
        :param fomModuleList: 单个 FOM 模块路径或 FOM 模块路径列表
        :param logicalTimeImplementationName: 逻辑时间实现名称, 通常为 "HLAfloat64Time" 或 "HLAinteger64Time"

        :raises CouldNotCreateLogicalTimeFactory: 无法创建逻辑时间工厂
        :raises InconsistentFDD: FDD 不一致
        :raises ErrorReadingFDD: 读取 FDD 错误
        :raises CouldNotOpenFDD: 无法打开 FDD
        :raises FederationExecutionAlreadyExists: 联邦执行已存在
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误

        :return: None
        """
        ...
    def createFederationExecutionWithMIM(
        self,
        federationExecutionName: str,
        fomModuleList: List[str],
        mimModule: str,
        logicalTimeImplementationName: Literal["HLAfloat64Time", "HLAinteger64Time"] = "HLAfloat64Time"
    ) -> None:
        """
        使用指定的 MIM 模块创建联邦执行.

        **本方法在0.10.0release中最后一个参数的传入有bug**

        :param federationExecutionName: 联邦执行的名称
        :param fomModuleList: FOM 模块路径列表
        :param mimModule: MIM 模块路径
        :param logicalTimeImplementationName: 逻辑时间实现名称, 通常为 "HLAfloat64Time" 或 "HLAinteger64Time"

        :raises CouldNotCreateLogicalTimeFactory: 无法创建逻辑时间工厂
        :raises InconsistentFDD: FDD 不一致
        :raises ErrorReadingFDD: 读取 FDD 错误
        :raises CouldNotOpenFDD: 无法打开 FDD
        :raises DesignatorIsHLAstandardMIM: 指示符是 HLA 标准 MIM
        :raises ErrorReadingMIM: 读取 MIM 错误
        :raises CouldNotOpenMIM: 无法打开 MIM
        :raises FederationExecutionAlreadyExists: 联邦执行已存在
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误

        :return: None
        """
        ...
    def createRegion(self, dimensions: Iterable[DimensionHandle]) -> RegionHandle:
        """
        创建一个区域 (Region).

        在 DDM 中，区域是维度的集合。创建区域后，你可以设置每个维度的范围（Range），
        并将其用于订阅或发布，从而实现精确的空间数据过滤。

        :param dimensions: 维度句柄的集合 (例如 [dim_handle1, dim_handle2]).
        :return: 返回新创建的 RegionHandle (区域句柄).

        :raises InvalidDimensionHandle: 维度句柄无效（例如该维度不在当前 FOM 中）.
        :raises SaveInProgress: 正在进行联邦保存.
        :raises RestoreInProgress: 正在进行联邦恢复.
        :raises FederateNotExecutionMember: 联邦成员不是执行成员.
        :raises NotConnected: 联邦成员未连接.
        :raises RTIinternalError: RTI 内部错误.
        """
        ...
    def decodeAttributeHandle(self, *args, **kwargs) -> Any: ...
    def decodeDimensionHandle(self, *args, **kwargs) -> Any: ...
    def decodeFederateHandle(self, *args, **kwargs) -> Any: ...
    def decodeInteractionClassHandle(self, *args, **kwargs) -> Any: ...
    def decodeMessageRetractionHandle(self, *args, **kwargs) -> Any: ...
    def decodeObjectClassHandle(self, *args, **kwargs) -> Any: ...
    def decodeObjectInstanceHandle(self, *args, **kwargs) -> Any: ...
    def decodeParameterHandle(self, *args, **kwargs) -> Any: ...
    def decodeRegionHandle(self, *args, **kwargs) -> Any: ...
    def deleteObjectInstance(
        self, 
        theObject: ObjectInstanceHandle, 
        userTag: bytes, 
        theTime: Optional[Union[float, int]] = None
    ) -> Optional[MessageRetractionHandle]:
        """
        在全联邦中删除对象实例.

        :param theObject: 要删除的对象实例句柄.
        :param userTag: 用户定义的元数据.
        :param theTime: 逻辑时间（可选）.
        :return: TSO 模式下返回 MessageRetractionHandle, 否则返回 None.
        
        :raises DeletePrivilegeNotHeld: 不具备删除特权.
        :raises ObjectInstanceNotKnown: 对象句柄无效.
        :raises InvalidLogicalTime: 逻辑时间无效.
        ...
        """
        ...
    def deleteRegion(self, theRegion: RegionHandle) -> None:
        """
        删除一个区域.

        从 RTI 中移除指定的区域。该操作是立即生效的，但前提是该区域目前没有
        被任何发布（Update）或订阅（Subscription）操作所引用。

        :param theRegion: 要删除的区域句柄。
        :return: None

        :raises RegionInUseForUpdateOrSubscription: 区域正在被使用。在删除前，必须先通过
                                                    unpublish/unsubscribe 或关联非 DDM 接口
                                                    解除该区域的所有绑定。
        :raises RegionNotCreatedByThisFederate: 试图删除一个不由当前成员创建的区域。
        :raises InvalidRegion: 区域句柄无效或已被删除。
        :raises SaveInProgress: 正在进行状态保存。
        :raises RestoreInProgress: 正在进行状态恢复。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 联邦成员未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def destroyFederationExecution(self, federationExecutionName: str) -> None:
        """
        销毁指定的联邦执行.

        :param federationExecutionName: 要销毁的联邦执行名称
        :raises FederatesCurrentlyJoined: 仍有联邦成员加入该联邦
        :raises FederationExecutionDoesNotExist: 指定的联邦执行不存在
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误

        :return: None
        """
        ...
    def disableAsynchronousDelivery(self) -> None:
        """
        关闭异步消息递送.

        关闭后，当成员处于时间推进请求的挂起状态时，RTI 将缓存 RO 消息，
        直到时间推进请求被批准 (Grant) 之后再进行递送。

        :return: None

        :raises AsynchronousDeliveryAlreadyDisabled: 异步递送模式已经处于关闭状态。
        :raises SaveInProgress: 联邦正在进行状态保存。
        :raises RestoreInProgress: 联邦正在进行状态恢复。
        :raises FederateNotExecutionMember: 联邦成员不再是当前执行的成员。
        :raises NotConnected: 联邦成员尚未连接到 RTI。
        :raises RTIinternalError: RTI 内部发生错误。
        """
        ...
    def disableAttributeRelevanceAdvisorySwitch(self) -> None:
        """
        关闭属性相关性咨询开关。
        
        关闭后，RTI 将不再发送关于具体属性订阅状态变化的咨询通知。
        
        :return: None
        :raises AttributeRelevanceAdvisorySwitchIsOff: 开关已经是关闭状态。
        :raises SaveInProgress: 联邦正在进行状态保存。
        :raises RestoreInProgress: 联邦正在进行状态恢复。
        :raises FederateNotExecutionMember: 联邦成员不再是当前执行的成员。
        :raises NotConnected: 未连接到 RTI。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def disableAttributeScopeAdvisorySwitch(self) -> None:
        """
        关闭属性范围咨询开关。
        
        :return: None
        :raises AttributeScopeAdvisorySwitchIsOff: 开关已经是关闭状态。
        :raises SaveInProgress: 正在保存状态。
        :raises RestoreInProgress: 正在恢复状态。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def disableCallbacks(self) -> None:
        """
        关闭回调分发。
        
        关闭后，收到的消息会继续在 RTI 内部排队，但调用 evokeCallback 
        将不会触发任何 Python 层面的回调。这常用于确保在某些关键初始化
        逻辑完成前，不会被突如其来的消息打断。
        
        :raises SaveInProgress: 联邦正在进行状态保存。
        :raises RestoreInProgress: 联邦正在进行状态恢复。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def disableInteractionRelevanceAdvisorySwitch(self) -> None:
        """
        关闭交互相关性咨询开关。
        
        :return: None
        :raises InteractionRelevanceAdvisorySwitchIsOff: 开关已经是关闭状态。
        :raises SaveInProgress: 联邦正在进行状态保存。
        :raises RestoreInProgress: 联邦正在进行状态恢复。
        :raises FederateNotExecutionMember: 联邦成员不再是当前执行的成员。
        :raises NotConnected: 未连接到 RTI。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def disableObjectClassRelevanceAdvisorySwitch(self) -> None:
        """
        关闭对象类相关性咨询开关。
        
        关闭后，RTI 将不再通知该成员关于对象类订阅状态的变化。
        
        :return: None
        :raises ObjectClassRelevanceAdvisorySwitchIsOff: 开关已经是关闭状态。
        :raises SaveInProgress: 联邦正在进行状态保存。
        :raises RestoreInProgress: 联邦正在进行状态恢复。
        :raises FederateNotExecutionMember: 联邦成员不再是当前执行的成员。
        :raises NotConnected: 未连接到 RTI。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def disableTimeConstrained(self) -> None:
        """
        关闭时间受限模式.

        立即停止对其他成员的时间依赖。关闭后，原本按 TSO 顺序缓存的消息
        将可能以接收序 (RO) 立即送达。

        :return: None

        :raises TimeConstrainedIsNotEnabled: 当前成员未开启受限模式，无法关闭。
        :raises SaveInProgress: 正在进行联邦保存。
        :raises RestoreInProgress: 正在进行联邦恢复。
        :raises FederateNotExecutionMember: 联邦成员不再是当前执行的成员。
        :raises NotConnected: 联邦成员未连接到 RTI。
        :raises RTIinternalError: RTI 内部出现错误。
        """
        ...
    def disableTimeRegulation(self) -> None:
        """
        关闭时间调节模式.

        调用后，当前联邦成员将不再调节其他成员的时间推进，
        同时也失去了发送带有时间戳（TSO）消息的能力。

        :return: None

        :raises TimeRegulationIsNotEnabled: 当前成员未处于时间调节模式（且没有待处理的开启请求）。
        :raises SaveInProgress: 正在进行保存过程。
        :raises RestoreInProgress: 正在进行恢复过程。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 联邦成员未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def disconnect(self) -> None:
        """
        断开联邦成员与 RTI 的连接.

        :raises FederateIsExecutionMember: 联邦成员仍是某个联邦执行的成员
        :raises CallNotAllowedFromWithinCallback: 在回调函数内部尝试调用此方法
        :raises RTIinternalError: RTI 内部发生错误

        :return: None
        """
        ...
    def enableAsynchronousDelivery(self) -> None:
        """
        开启异步消息递送.

        开启后，即使联邦成员正处于时间推进请求（如 TAR, NMR）的挂起等待状态，
        RTI 也会立即递送所有接收序 (RO) 消息。
        
        如果不开启此功能，RO 消息通常只会在成员处于“时间空闲”状态或显式推进时间时递送。

        :return: None

        :raises AsynchronousDeliveryAlreadyEnabled: 异步递送模式已经处于开启状态。
        :raises SaveInProgress: 联邦正在进行状态保存。
        :raises RestoreInProgress: 联邦正在进行状态恢复。
        :raises FederateNotExecutionMember: 联邦成员不再是当前执行的成员。
        :raises NotConnected: 联邦成员尚未连接到 RTI。
        :raises RTIinternalError: RTI 内部发生错误。
        """
        ...
    def enableAttributeRelevanceAdvisorySwitch(self) -> None:
        """
        开启属性相关性咨询开关。
        
        开启后，当有其他联邦成员开始或停止订阅该成员所拥有的属性时，
        RTI 会通过 FederateAmbassador 发送属性级别的咨询回调。
        
        :return: None
        :raises AttributeRelevanceAdvisorySwitchIsOn: 开关已经是开启状态。
        :raises SaveInProgress: 联邦正在进行状态保存。
        :raises RestoreInProgress: 联邦正在进行状态恢复。
        :raises FederateNotExecutionMember: 联邦成员不再是当前执行的成员。
        :raises NotConnected: 未连接到 RTI。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def enableAttributeScopeAdvisorySwitch(self) -> None:
        """
        开启属性范围咨询开关。
        
        开启后，当对象实例属性进入或离开订阅者的区域范围时，
        RTI 会通过 FederateAmbassador 发送范围相关的咨询回调。
        
        :return: None
        :raises AttributeScopeAdvisorySwitchIsOn: 开关已经是开启状态。
        :raises SaveInProgress: 正在保存状态。
        :raises RestoreInProgress: 正在恢复状态。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def enableCallbacks(self) -> None:
        """
        开启回调分发。
        
        开启后，调用 evokeCallback 或 evokeMultipleCallbacks 将会导致 
        FederateAmbassador 中的回调方法被触发。
        
        :raises SaveInProgress: 联邦正在进行状态保存。
        :raises RestoreInProgress: 联邦正在进行状态恢复。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def enableInteractionRelevanceAdvisorySwitch(self) -> None:
        """
        开启交互相关性咨询开关。
        
        开启后，当有其他联邦成员开始或停止订阅该成员所发布的交互类时，
        RTI 会通过 FederateAmbassador 发送咨询回调。
        
        :return: None
        :raises InteractionRelevanceAdvisorySwitchIsOn: 开关已经是开启状态。
        :raises SaveInProgress: 联邦正在进行状态保存。
        :raises RestoreInProgress: 联邦正在进行状态恢复。
        :raises FederateNotExecutionMember: 联邦成员不再是当前执行的成员。
        :raises NotConnected: 未连接到 RTI。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def enableObjectClassRelevanceAdvisorySwitch(self) -> None:
        """
        开启对象类相关性咨询开关。
        
        开启后，当有其他联邦成员开始或停止订阅该成员所发布的对象类时，
        RTI 会通过 FederateAmbassador 发送咨询回调。
        
        :return: None
        :raises ObjectClassRelevanceAdvisorySwitchIsOn: 开关已经是开启状态。
        :raises SaveInProgress: 联邦正在进行状态保存。
        :raises RestoreInProgress: 联邦正在进行状态恢复。
        :raises FederateNotExecutionMember: 联邦成员不再是当前执行的成员。
        :raises NotConnected: 未连接到 RTI。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def enableTimeConstrained(self) -> None:
        """
        开启时间受限模式 (Time Constrained).

        请求使当前联邦成员的时间推进受联邦中其他调节成员的限制。
        开启后，该成员将按照时间戳顺序 (TSO) 接收消息，确保不会收到“过去”的消息。
        
        这是一个异步请求，RTI 会在准备就绪时通过 
        FederateAmbassador.timeConstrainedEnabled 回调进行确认。

        :return: None

        :raises InTimeAdvancingState: 联邦成员正在请求推进时间（如已调用 timeAdvanceRequest）。
        :raises RequestForTimeConstrainedPending: 已经有一个正在处理中的开启受限模式请求。
        :raises TimeConstrainedAlreadyEnabled: 受限模式已经处于开启状态。
        :raises SaveInProgress: 正在进行联邦保存。
        :raises RestoreInProgress: 正在进行联邦恢复。
        :raises FederateNotExecutionMember: 联邦成员不再是当前执行的成员。
        :raises NotConnected: 联邦成员未连接到 RTI。
        :raises RTIinternalError: RTI 内部出现错误。
        """
        ...
    def enableTimeRegulation(
        self,
        lookahead: Union[float, int]
    ) -> None:
        """
        启用时间调节（Time Regulation）.
        
        一旦启用，该联邦成员产生的事件将带有时间戳，且 RTI 将确保该成员
        能够调节其他‘时间受限’成员的时间推进.
        
        :param lookahead: 最小预见量（Lookahead）.
            - 如果使用 HLAfloat64Time，应传入 float（或可转为 float 的对象）.
            - 如果使用 HLAinteger64Time，应传入 int.
            - 该值必须是非负的，代表该成员能够发送的最早消息相对于当前时间的时间间隔.

        :return: None

        :raises InvalidLookahead: 预见量无效（如为负数）.
        :raises InTimeAdvancingState: 联邦成员当前正处于时间推进状态中.
        :raises RequestForTimeRegulationPending: 之前已经发送过启用请求，尚在处理中.
        :raises TimeRegulationAlreadyEnabled: 时间调节功能已经启用.
        :raises SaveInProgress: 联邦正在进行保存操作.
        :raises RestoreInProgress: 联邦正在进行恢复操作.
        :raises FederateNotExecutionMember: 该联邦成员尚未加入任何联邦执行.
        :raises NotConnected: 尚未连接到 RTI.
        :raises RTIinternalError: RTI 内部错误.
        """
        ...
    def evokeCallback(
        self,
        approximateMinimumTimeInSeconds: float
    ) -> bool:
        """
        允许 RTI 在至少指定的最小时间内处理回调。
        
        :param approximateMinimumTimeInSeconds: RTI 处理回调的最小目标时间（秒）。
        :return: 如果 RTI 队列中还有更多回调待处理，返回 True。
        
        :raises CallNotAllowedFromWithinCallback: 禁止在回调函数内部递归调用。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def evokeMultipleCallbacks(
        self, 
        approximateMinimumTimeInSeconds: float, 
        approximateMaximumTimeInSeconds: float
    ) -> bool:
        """
        允许 RTI 在指定的时间窗口内处理尽可能多的回调。
        
        :param approximateMinimumTimeInSeconds: 最小处理时间。
        :param approximateMaximumTimeInSeconds: 最大处理时间（防止单个调用阻塞主循环太久）。
        :return: 如果队列中还有回调，返回 True。
        """
        ...
    def federateRestoreComplete(self) -> None:
        """
        通知 RTI 联邦成员已完成本地状态的恢复.

        该方法应在联邦成员成功根据 RTI 指定的保存点加载完内部状态后调用.

        :raises RestoreNotRequested: 未请求恢复过程
        :raises SaveInProgress: 正在进行保存过程
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误

        :return: None
        """
        ...
    def federateRestoreNotComplete(self) -> None:
        """
        通知 RTI 联邦成员未能完成本地状态的恢复.

        如果在恢复过程中由于某些原因（如找不到备份文件或数据损坏）导致恢复失败，应调用此方法.

        :raises RestoreNotRequested: 未请求恢复过程
        :raises SaveInProgress: 正在进行保存过程
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误

        :return: None
        """
        ...
    def federateSaveBegun(self) -> None:
        """
        通知 RTI 联邦成员已开始保存其本地状态.

        通常在收到 initiateFederateSave 回调后调用此方法.

        :raises SaveNotInitiated: 未启动保存过程
        :raises RestoreInProgress: 正在进行恢复过程
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误

        :return: None
        """
        ...
    def federateSaveComplete(self) -> None:
        """
        通知 RTI 联邦成员已完成本地状态的保存.

        该方法应在联邦成员完成其所有内部状态持久化后调用.

        :raises FederateHasNotBegunSave: 联邦成员尚未开始保存过程
        :raises RestoreInProgress: 正在进行恢复过程
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误

        :return: None
        """
        ...
    def federateSaveNotComplete(self) -> None:
        """
        通知 RTI 联邦成员未能完成本地状态的保存.

        如果在保存过程中出现内部错误导致无法完成状态持久化, 应调用此方法.

        :raises FederateHasNotBegunSave: 联邦成员尚未开始保存过程
        :raises RestoreInProgress: 正在进行恢复过程
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误

        :return: None
        """
        ...
    def flushQueueRequest(self, theTime: Union[float, int]) -> None:
        """
        请求清空消息队列 (FQR).

        要求 RTI 立即递送内部队列中所有时间戳 <= theTime 的 TSO 消息。
        
        逻辑规则如下：
        1. RTI 会立即递送当前已在队列中且时间戳 <= theTime 的所有消息。
        2. RTI 随后会通过 timeAdvanceGrant 批准时间推进。
        3. 注意：这并不保证后续不会收到时间戳更小的消息（即违反因果关系），
           因为它跳过了针对其他调节成员的保守等待。它通常用于需要尽快处理
           已有数据或在某些特定同步点强制刷新状态的场景。

        :param theTime: 目标逻辑时间的上限（绝对值）。
        :return: None

        :raises LogicalTimeAlreadyPassed: 目标时间小于或等于当前逻辑时间。
        :raises InvalidLogicalTime: 目标时间无效。
        :raises InTimeAdvancingState: 已经有一个挂起的时间推进请求。
        :raises RequestForTimeRegulationPending: 正在处理开启时间调节的请求。
        :raises RequestForTimeConstrainedPending: 正在处理开启时间受限的请求。
        :raises SaveInProgress: 联邦正在进行状态保存。
        :raises RestoreInProgress: 联邦正在进行状态恢复。
        :raises FederateNotExecutionMember: 联邦成员不再是当前执行的成员。
        :raises NotConnected: 联邦成员未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def getAttributeHandle(self, whichClass: ObjectClassHandle, theAttributeName: str) -> AttributeHandle:
        """
        获取指定对象类中属性的句柄。

        :param whichClass: 属性所属的对象类句柄。
        :param theAttributeName: 属性名称（字符串）。
        :return: 对应的 AttributeHandle。

        :raises NameNotFound: 该类或其父类中未定义此名称的属性。
        :raises InvalidObjectClassHandle: 提供的类句柄无效。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def getAttributeName(self, whichClass: ObjectClassHandle, theHandle: AttributeHandle) -> str:
        """
        获取指定对象类中属性句柄对应的名称。

        :param whichClass: 属性所属的对象类句柄。
        :param theHandle: 属性句柄。
        :return: 属性名称字符串。

        :raises InvalidObjectClassHandle: 类句柄无效。
        :raises InvalidAttributeHandle: 属性句柄格式错误。
        :raises AttributeNotDefined: 该属性在指定的类中未定义。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def getAutomaticResignDirective(self) -> str:
        """
        获取当前的自动退出指令。

        返回当前设置的、在意外断开连接时执行的退出动作。

        :return: 退出动作的字符串表示（如 "DELETE_OBJECTS", "NO_ACTION" 等）。
        :raises FederateNotExecutionMember: 联邦成员不再是当前执行的成员。
        :raises NotConnected: 未连接到 RTI。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def getAvailableDimensionsForClassAttribute(
        self, 
        theClass: ObjectClassHandle, 
        theAttribute: AttributeHandle
    ) -> Set[DimensionHandle]:
        """
        获取指定对象类属性可用的维度集合。

        返回该属性在 FOM 中定义的路由空间所包含的所有维度句柄。
        只有这些维度才能被用于该属性的区域（Region）设置。

        :param theClass: 对象类句柄。
        :param theAttribute: 属性句柄。
        :return: 维度句柄集合（DimensionHandleSet）。

        :raises AttributeNotDefined: 该属性在指定的类中未定义。
        :raises InvalidAttributeHandle: 属性句柄无效。
        :raises InvalidObjectClassHandle: 类句柄无效。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def getAvailableDimensionsForInteractionClass(
        self, 
        theClass: InteractionClassHandle
    ) -> Set[DimensionHandle]:
        """
        获取指定交互类可用的维度集合。

        返回该交互类在 FOM 中定义的路由空间所包含的所有维度句柄。
        在发送或订阅带区域的交互时，必须使用这些维度定义的区域。

        :param theClass: 交互类句柄。
        :return: 维度句柄集合 (DimensionHandleSet)。

        :raises InvalidInteractionClassHandle: 提供的交互类句柄无效。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def getDimensionHandle(self, theName: str) -> DimensionHandle:
        """
        根据维度名称获取其句柄。

        在 DDM 操作中，你需要此句柄来定义 DimensionHandleSet，
        进而创建 Region。

        :param theName: 维度的名称（例如 "Latitude", "Longitude"）。
        :return: 对应的 DimensionHandle。

        :raises NameNotFound: FOM 文件中未定义该名称的维度。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def getDimensionHandleSet(self, theRegion: RegionHandle) -> Set[DimensionHandle]:
        """
        获取与指定区域句柄关联的维度集合。

        :param theRegion: 区域句柄。
        :return: 包含该区域所有维度句柄的集合（DimensionHandleSet）。

        :raises InvalidRegion: 区域句柄无效或已被删除。
        :raises SaveInProgress: 正在保存状态。
        :raises RestoreInProgress: 正在恢复状态。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 未连接到 RTI。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def getDimensionName(self, theHandle: DimensionHandle) -> str:
        """
        根据维度句柄获取其名称。

        :param theHandle: 维度句柄。
        :return: 对应的维度名称字符串。

        :raises InvalidDimensionHandle: 句柄无效。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def getDimensionUpperBound(self, theHandle: DimensionHandle) -> int:
        """
        获取指定维度的上限值。

        在 HLA DDM 中，所有维度的取值范围都是从 0 到 UpperBound-1。
        在设置区域范围（setRange）之前，必须确保数值不超过此上限。

        :param theHandle: 维度句柄。
        :return: 维度的上限（通常为一个很大的无符号整数）。

        :raises InvalidDimensionHandle: 维度句柄无效。
        ... (通用异常略)
        """
        ...
    def getFederateHandle(self, theName: str) -> FederateHandle:
        """
        根据联邦成员名称获取其句柄。

        :param theName: 联邦成员的名称字符串。
        :return: 对应的 FederateHandle 对象。

        :raises NameNotFound: 联邦中不存在该名称的成员。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def getFederateName(self, theHandle: FederateHandle) -> str:
        """
        根据联邦成员句柄获取其名称。

        :param theHandle: 联邦成员句柄。
        :return: 对应的名称字符串。

        :raises InvalidFederateHandle: 句柄格式无效。
        :raises FederateHandleNotKnown: RTI 无法识别该句柄（例如该成员已退出）。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def getInteractionClassHandle(self, theName: str) -> InteractionClassHandle:
        """
        根据交互类名称获取其句柄。

        :param theName: 交互类的全路径名称（例如 "HLAinteractionRoot.Communication.RadioMessage"）。
        :return: 对应的 InteractionClassHandle。

        :raises NameNotFound: FOM 中未定义该名称的交互类。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 未连接到 RTI。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def getInteractionClassName(self, theHandle: InteractionClassHandle) -> str:
        """
        根据交互类句柄获取其全路径名称。

        常用于在接收到 receiveInteraction 回调时，将传入的句柄转换为人类可读的类名。

        :param theHandle: 交互类句柄。
        :return: 交互类的全路径名称字符串。

        :raises InvalidInteractionClassHandle: 句柄无效或不属于当前联邦。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def getKnownObjectClassHandle(self, theObject: ObjectInstanceHandle) -> ObjectClassHandle:
        """
        获取已知对象实例所属的对象类句柄。

        当你已知一个实例句柄，但需要确定它是哪个类（以查找属性句柄或执行类特定逻辑）时使用。

        :param theObject: 对象实例句柄。
        :return: 对应的 ObjectClassHandle。

        :raises ObjectInstanceNotKnown: 对象实例不存在或对当前成员不可见。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def getObjectClassHandle(self, theName: str) -> ObjectClassHandle:
        """
        根据对象类名称获取其句柄。

        通常在初始化阶段调用，以便后续进行发布（Publish）或订阅（Subscribe）。

        :param theName: 对象类的全路径名称（如 "HLAobjectRoot.BaseEntity"）。
        :return: 对应的 ObjectClassHandle。

        :raises NameNotFound: FOM 中未定义该名称的对象类。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def getObjectClassName(self, theHandle: ObjectClassHandle) -> str:
        """
        根据对象类句柄获取其全路径名称。

        常用于在收到 discoverObjectInstance 回调后，识别发现的对象具体属于哪个类。

        :param theHandle: 对象类句柄。
        :return: 对象类的名称字符串。

        :raises InvalidObjectClassHandle: 句柄无效。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def getObjectInstanceHandle(self, theName: str) -> ObjectInstanceHandle:
        """
        根据对象实例名称获取其句柄。

        :param theName: 对象实例的名称（例如 "Tank_01"）。
        :return: 对应的 ObjectInstanceHandle。

        :raises ObjectInstanceNotKnown: 联邦中不存在该名称的对象实例，或者该实例对当前成员不可见。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def getObjectInstanceName(self, theHandle: ObjectInstanceHandle) -> str:
        """
        根据对象实例句柄获取其名称。

        :param theHandle: 对象实例句柄。
        :return: 对应的实例名称字符串。

        :raises ObjectInstanceNotKnown: 该句柄无效或对应的对象已被删除。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def getOrderName(self, theType: OrderType) -> str:
        """
        根据排序类型句柄获取其名称。

        :param theType: 排序类型句柄。
        :return: 排序类型的名称字符串（如 "TIMESTAMP"）。

        :raises InvalidOrderType: 排序类型句柄无效。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def getOrderType(self, theName: str) -> OrderType:
        """
        根据排序类型名称获取其句柄。

        :param theName: 排序类型的名称（如 "TIMESTAMP" 或 "RECEIVE"）。
        :return: 对应的 OrderType 句柄对象。

        :raises InvalidOrderName: FOM 中未定义该名称或名称拼写错误。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def getParameterHandle(self, whichClass: InteractionClassHandle, theParameterName: str) -> ParameterHandle:
        """
        获取指定交互类中参数的句柄。

        :param whichClass: 参数所属的交互类句柄。
        :param theParameterName: 参数名称（字符串）。
        :return: 对应的 ParameterHandle。

        :raises NameNotFound: 该交互类（或其父类）中未定义此名称的参数。
        :raises InvalidInteractionClassHandle: 提供的交互类句柄无效。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def getParameterName(self, whichClass: InteractionClassHandle, theHandle: ParameterHandle) -> str:
        """
        获取指定交互类中参数句柄对应的名称。

        :param whichClass: 参数所属的交互类句柄。
        :param theHandle: 参数句柄。
        :return: 参数名称字符串。

        :raises InvalidInteractionClassHandle: 交互类句柄无效。
        :raises InvalidParameterHandle: 参数句柄格式错误。
        :raises InteractionParameterNotDefined: 该参数在指定的交互类中未定义。
        ... (其他通用异常)
        """
        ...
    def getRangeBounds(self, theRegion: RegionHandle, theDimension: DimensionHandle) -> Tuple[int, int]:
        """
        获取指定区域在特定维度上的范围边界。

        :param theRegion: 区域句柄。
        :param theDimension: 维度句柄。
        :return: 一个包含 (lowerBound, upperBound) 的元组。

        :raises InvalidRegion: 区域无效。
        :raises RegionDoesNotContainSpecifiedDimension: 该区域不包含此维度。
        :raises SaveInProgress: 正在进行保存过程.
        :raises RestoreInProgress: 正在进行恢复过程.
        :raises FederateNotExecutionMember: 联邦成员不是执行成员.
        :raises NotConnected: 联邦成员未连接.
        :raises RTIinternalError: RTI 内部错误.
        """
        ...
    def getTimeFactory(self) -> Any:
        """
        获取逻辑时间工厂。(未完成)
        
        该工厂用于创建 LogicalTime 和 LogicalTimeInterval 对象。
        这些对象是后续调用 timeAdvanceRequest 等时间管理服务的基础。

        :return: 一个 LogicalTimeFactory 实例。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 未连接到 RTI。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def getTransportationName(self, theType: TransportationType) -> str:
        """
        根据传输类型句柄获取其名称。

        :param theType: 传输类型句柄。
        :return: 传输类型的名称字符串。

        :raises InvalidTransportationType: 传输类型句柄无效。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def getTransportationType(self, theName: str) -> TransportationType:
        """
        根据传输类型名称获取其句柄。

        :param theName: 传输类型的名称（如 "HLA_RELIABLE" 或 "HLA_BEST_EFFORT"）。
        :return: 对应的 TransportationType 句柄对象。

        :raises InvalidTransportationName: FOM 中未定义该名称或 RTI 不支持。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def getUpdateRateValue(self, updateRateDesignator: str) -> float:
        """
        获取更新速率标识符对应的数值。

        将 FOM 中定义的字符串标识符（如 "Low", "High", "60Hz"）转换为
        对应的每秒更新次数（Hz）。

        :param updateRateDesignator: 更新速率标识符。
        :return: 对应的频率数值 (float)。

        :raises InvalidUpdateRateDesignator: 标识符未在 FOM 中定义。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def getUpdateRateValueForAttribute(
        self, 
        theObject: ObjectInstanceHandle, 
        theAttribute: AttributeHandle
    ) -> None:
        """
        查询特定对象实例属性当前的有效更新速率。

        注意：根据底层 C++ 实现，此方法当前仅触发 RTI 查询，
        不直接返回数值（返回 None）。这通常用于同步 RTI 内部的速率状态。

        :param theObject: 对象实例句柄。
        :param theAttribute: 属性句柄。
        :return: None

        :raises ObjectInstanceNotKnown: 对象实例不存在。
        :raises AttributeNotDefined: 属性句柄无效。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def isAttributeOwnedByFederate(
        self, 
        theObject: ObjectInstanceHandle, 
        theAttribute: AttributeHandle
    ) -> bool:
        """
        检查当前成员是否拥有该属性的所有权.

        这是一个同步调用，立即返回当前联邦成员是否为该属性的拥有者。

        :param theObject: 对象实例句柄.
        :param theAttribute: 属性句柄.

        :return: 如果当前成员拥有该属性则返回 True，否则返回 False.

        :raises AttributeNotDefined: 属性句柄无效.
        :raises ObjectInstanceNotKnown: 对象实例不存在.
        :raises SaveInProgress: 正在进行保存过程.
        :raises RestoreInProgress: 正在进行恢复过程.
        :raises FederateNotExecutionMember: 联邦成员不是执行成员.
        :raises NotConnected: 联邦成员未连接.
        :raises RTIinternalError: RTI 内部错误.
        """
        ...
    @overload
    def joinFederationExecution(
        self,
        federateName: str,
        federateType: str,
        federationExecutionName: str,
        additionalFomModules: List[str] = []
    ) -> FederateHandle: ...
    @overload
    def joinFederationExecution(
        self,
        federateType: str,
        federationExecutionName: str,
        additionalFomModules: List[str] = []
    ) -> FederateHandle: ...
    def joinFederationExecution(
        self,
        arg1: str,
        arg2: str,
        arg3: Union[str, List[str]] = None,
        arg4: List[str] = None
    ) -> FederateHandle:
        """
        加入联邦执行.

        该方法支持多种调用方式:
        1. joinFederationExecution(federateName, federateType, federationExecutionName, [additionalFomModules])
        2. joinFederationExecution(federateType, federationExecutionName, [additionalFomModules])

        :param arg1: 联邦成员名称 或 联邦成员类型
        :param arg2: 联邦成员类型 或 联邦执行名称
        :param arg3: 联邦执行名称 或 额外的 FOM 模块列表
        :param arg4: 额外的 FOM 模块列表

        :raises CouldNotCreateLogicalTimeFactory: 无法创建逻辑时间工厂
        :raises FederationExecutionDoesNotExist: 联邦执行不存在
        :raises InconsistentFDD: FDD 不一致
        :raises ErrorReadingFDD: 读取 FDD 错误
        :raises CouldNotOpenFDD: 无法打开 FDD
        :raises SaveInProgress: 正在保存状态
        :raises RestoreInProgress: 正在恢复状态
        :raises FederateNameAlreadyInUse: 联邦成员名称已被使用
        :raises FederateAlreadyExecutionMember: 联邦成员已是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises CallNotAllowedFromWithinCallback: 在回调函数内部尝试调用此方法
        :raises RTIinternalError: RTI 内部发生错误

        :return: 返回加入成功后的联邦成员句柄
        """
        ...
    def listFederationExecutions(self) -> None:
        """
        请求 RTI 列出当前所有的联邦执行.

        该方法通常是异步的, 查询结果将通过联邦大使的回调方法返回.

        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误

        :return: None
        """
        ...
    def localDeleteObjectInstance(self, theObject: ObjectInstanceHandle) -> None:
        """
        仅在本地删除对象实例.

        此操作仅影响调用者，不影响联邦中其他成员。

        :param theObject: 要在本地清理的对象实例句柄.
        :return: None

        :raises FederateOwnsAttributes: 当前成员仍拥有该对象属性所有权.
        :raises OwnershipAcquisitionPending: 尚有所有权请求在处理中.
        :raises ObjectInstanceNotKnown: 对象句柄无效.
        ...
        """
        ...
    def modifyLookahead(self, lookahead: Union[float, int]) -> None:
        """
        修改当前的预览值 (Lookahead).

        允许时间调节成员在运行时更改其 lookahead 值。
        新的 lookahead 会立即生效，影响后续的时间推进请求和 TSO 消息发送。

        :param lookahead: 新的预览值（时间间隔）。
                          若为 HLAfloat64Time，传入 float；
                          若为 HLAinteger64Time，传入 int。
        :return: None

        :raises InvalidLookahead: 预览值无效（如为负数或小于 epsilon）。
        :raises InTimeAdvancingState: 成员正处于时间推进请求过程中，不能修改。
        :raises TimeRegulationIsNotEnabled: 当前成员未开启时间调节模式。
        :raises SaveInProgress: 正在进行状态保存。
        :raises RestoreInProgress: 正在进行状态恢复。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 联邦成员未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def negotiatedAttributeOwnershipDivestiture(
        self, 
        theObject: ObjectInstanceHandle, 
        theAttributes: Set[AttributeHandle], 
        userTag: bytes
    ) -> None:
        """
        协商式放弃属性所有权.

        告知 RTI 当前成员希望放弃指定属性的所有权。RTI 会寻找感兴趣的接管者。
        在接管者出现之前，当前成员仍需负责更新这些属性。

        :param theObject: 对象实例句柄.
        :param theAttributes: 打算放弃所有权的属性句柄集合.
        :param userTag: 用户定义的元数据（字节流）.

        :return: None

        :raises AttributeAlreadyBeingDivested: 属性已处于放弃请求过程中.
        :raises AttributeNotOwned: 当前成员不拥有这些属性.
        :raises AttributeNotDefined: 属性句柄无效.
        :raises ObjectInstanceNotKnown: 对象实例不存在.
        :raises SaveInProgress: 正在进行保存过程.
        :raises RestoreInProgress: 正在进行恢复过程.
        :raises FederateNotExecutionMember: 联邦成员不是执行成员.
        :raises NotConnected: 联邦成员未连接.
        :raises RTIinternalError: RTI 内部错误.
        """
        ...
    def nextMessageRequest(self, theTime: Union[float, int]) -> None:
        """
        请求推进到下一条消息或指定时间 (NMR).

        申请将逻辑时间推进到 theTime。
        
        逻辑规则如下：
        1. 如果 RTI 发现有一条 TSO 消息的时间戳 T_msg <= theTime，
           RTI 将递送该消息，并通过 timeAdvanceGrant(T_msg) 批准你推进到该消息的时间。
        2. 如果没有任何 TSO 消息的时间戳 <= theTime，
           RTI 将通过 timeAdvanceGrant(theTime) 批准你推进到 theTime。

        :param theTime: 目标逻辑时间的上限（绝对值）。
        :return: None

        :raises LogicalTimeAlreadyPassed: 目标时间小于或等于当前逻辑时间。
        :raises InvalidLogicalTime: 目标时间无效。
        :raises InTimeAdvancingState: 已经有一个挂起的时间推进请求。
        :raises RequestForTimeRegulationPending: 正在处理开启时间调节的请求。
        :raises RequestForTimeConstrainedPending: 正在处理开启时间受限的请求。
        :raises SaveInProgress: 联邦正在进行状态保存。
        :raises RestoreInProgress: 联邦正在进行状态恢复。
        :raises FederateNotExecutionMember: 联邦成员不再是当前执行的成员。
        :raises NotConnected: 联邦成员未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def nextMessageRequestAvailable(self, theTime: Union[float, int]) -> None:
        """
        请求推进到下一条消息或指定时间（允许处理可用消息）(NMRA).

        这是 `nextMessageRequest` 的一个变体。
        
        它允许 RTI 在确定“全局最早时间”之前，先将内部队列中已经就绪的消息递送给成员。
        这在复杂的死锁预防和高性能仿真中非常有用，因为它减少了成员在等待全联邦同步时的空转时间。

        :param theTime: 目标逻辑时间的上限（绝对值）。
        :return: None

        :raises LogicalTimeAlreadyPassed: 目标时间小于或等于当前逻辑时间。
        :raises InvalidLogicalTime: 目标时间无效。
        :raises InTimeAdvancingState: 已经有一个挂起的时间推进请求。
        :raises RequestForTimeRegulationPending: 正在处理开启时间调节的请求。
        :raises RequestForTimeConstrainedPending: 正在处理开启时间受限的请求。
        :raises SaveInProgress: 正在进行状态保存。
        :raises RestoreInProgress: 正在进行状态恢复。
        :raises FederateNotExecutionMember: 联邦成员不再是当前执行的成员。
        :raises NotConnected: 联邦成员未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def normalizeFederateHandle(self, theFederateHandle: FederateHandle) -> int:
        """
        将抽象的联邦成员句柄转换为归一化的整数。

        :param theFederateHandle: 联邦成员句柄对象。
        :return: 归一化后的整数值（unsigned long）。

        :raises InvalidFederateHandle: 传入的句柄无效。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def normalizeServiceGroup(self, theServiceGroup: ServiceGroup) -> int:
        """
        将服务组（Service Group）枚举值转换为归一化的整数。

        服务组定义了 HLA 的不同服务领域（如声明管理、对象管理、时间管理等）。

        :param theServiceGroup: 服务组枚举对象。
        :return: 归一化后的整数值（unsigned long）。

        :raises InvalidFederateHandle: 传入的句柄或服务组无效（注：此处底层复用了句柄异常）。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def publishInteractionClass(
        self, 
        theInteraction: InteractionClassHandle
    ) -> None:
        """
        发布交互类.

        告知 RTI 联邦成员将要发送该类型的交互（消息）.

        :param theInteraction: 交互类句柄
        :raises InteractionClassNotDefined: 交互类未定义
        :raises SaveInProgress: 正在进行保存过程
        :raises RestoreInProgress: 正在进行恢复过程
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误
        """
        ...
    def publishObjectClassAttributes(
        self, 
        theClass: ObjectClassHandle, 
        attributeList: Set[AttributeHandle]
    ) -> None:
        """
        发布指定对象类的属性.

        告知 RTI 联邦成员将要负责提供和更新这些属性的值.

        :param theClass: 对象类的句柄
        :param attributeList: 要发布的属性句柄集合

        :raises AttributeNotDefined: 属性未定义
        :raises ObjectClassNotDefined: 对象类未定义
        :raises SaveInProgress: 正在进行保存过程
        :raises RestoreInProgress: 正在进行恢复过程
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误

        :return: None
        """
        ...
    def queryAttributeOwnership(
        self, 
        theObject: ObjectInstanceHandle, 
        theAttribute: AttributeHandle
    ) -> None:
        """
        查询属性的所有权状态.

        请求 RTI 报告指定对象属性的当前拥有者。
        结果将通过 FederateAmbassador.informAttributeOwnership 返回.

        :param theObject: 对象实例句柄.
        :param theAttribute: 需要查询的属性句柄.

        :return: None

        :raises AttributeNotDefined: 属性句柄无效.
        :raises ObjectInstanceNotKnown: 对象实例不存在.
        :raises SaveInProgress: 正在进行保存过程.
        :raises RestoreInProgress: 正在进行恢复过程.
        :raises FederateNotExecutionMember: 联邦成员不是执行成员.
        :raises NotConnected: 联邦成员未连接.
        :raises RTIinternalError: RTI 内部错误.
        """
        ...
    def queryAttributeTransportationType(
        self, 
        theObject: ObjectInstanceHandle, 
        theAttribute: AttributeHandle
    ) -> None:
        """
        查询属性当前的传输类型.

        请求 RTI 报告指定实例属性的传输类型 (Reliable 或 Best Effort).
        结果将通过 FederateAmbassador.reportAttributeTransportationType 返回.

        :param theObject: 对象实例句柄.
        :param theAttribute: 属性句柄.

        :return: None

        :raises AttributeNotDefined: 属性句柄无效.
        :raises ObjectInstanceNotKnown: 对象实例不存在.
        :raises SaveInProgress: 正在进行保存过程.
        :raises RestoreInProgress: 正在进行恢复过程.
        :raises FederateNotExecutionMember: 联邦成员不是执行成员.
        :raises NotConnected: 联邦成员未连接.
        :raises RTIinternalError: RTI 内部错误.
        """
        ...
    def queryFederationRestoreStatus(self) -> None:
        """
        查询联邦恢复状态.

        请求 RTI 报告当前或最近一次联邦恢复操作的状态, 结果将通过联邦大使的回调方法返回.

        :raises SaveInProgress: 正在进行保存过程
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误

        :return: None
        """
        ...
    def queryFederationSaveStatus(self) -> None:
        """
        查询联邦保存状态.

        请求 RTI 报告当前或最近一次联邦保存操作的状态, 结果将通过联邦大使的回调方法返回.

        :raises RestoreInProgress: 正在进行恢复过程
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误

        :return: None
        """
        ...
    def queryGALT(self) -> Optional[Union[float, int]]:
        """
        查询最大可用逻辑时间 (GALT).

        GALT 定义了当前联邦成员在不接收到任何“过去”消息的情况下，
        理论上可以推进到的最高时间上限。

        :return: 返回 GALT 的值（float 或 int）。
                 如果由于某种原因（如当前未开启时间受限模式）导致 GALT 未定义，则返回 None。

        :raises SaveInProgress: 联邦正在进行状态保存。
        :raises RestoreInProgress: 联邦正在进行状态恢复。
        :raises FederateNotExecutionMember: 该成员已不再是当前联邦执行体的成员。
        :raises NotConnected: 联邦成员尚未连接到 RTI。
        :raises RTIinternalError: RTI 内部发生不可恢复的错误。
        """
        ...
    def queryInteractionTransportationType(
        self, 
        theFederate: FederateHandle, 
        theInteraction: InteractionClassHandle
    ) -> None:
        """
        查询指定联邦成员对特定交互类使用的传输类型.

        请求 RTI 报告目标联邦成员发送该交互类时使用的传输方式.
        结果将通过 FederateAmbassador.reportInteractionTransportationType 返回.

        :param theFederate: 目标联邦成员句柄.
        :param theInteraction: 交互类句柄.

        :return: None

        :raises InteractionClassNotDefined: 交互类句柄无效.
        :raises SaveInProgress: 正在进行保存过程.
        :raises RestoreInProgress: 正在进行恢复过程.
        :raises FederateNotExecutionMember: 联邦成员不是执行成员.
        :raises NotConnected: 联邦成员未连接.
        :raises RTIinternalError: RTI 内部错误.
        """
        ...
    def queryLITS(self) -> Optional[Union[float, int]]:
        """
        查询最小入站时间戳 (LITS - Least Incoming Time Stamp).

        LITS 代表了当前已经在 RTI 内部队列中等待递送，或者可能即将产生的 TSO 消息中，
        最小（最早）的时间戳。

        :return: 返回 LITS 的值。如果当前 LITS 未定义（例如没有任何调节成员），则返回 None。
        :raises SaveInProgress: 联邦正在进行状态保存。
        :raises RestoreInProgress: 联邦正在进行状态恢复。
        :raises FederateNotExecutionMember: 联邦成员不再是当前执行的成员。
        :raises NotConnected: 联邦成员未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def queryLogicalTime(self) -> Union[float, int]:
        """
        查询当前逻辑时间.

        返回该联邦成员当前已被 RTI 批准的逻辑时间点。
        
        注意：如果你发起了一个时间推进请求（如 TAR），在收到 timeAdvanceGrant 
        回调之前，此方法返回的依然是旧的时间。

        :return: 当前逻辑时间（float 或 int）。
        :raises SaveInProgress: 联邦正在进行状态保存。
        :raises RestoreInProgress: 联邦正在进行状态恢复。
        :raises FederateNotExecutionMember: 联邦成员不再是当前执行的成员。
        :raises NotConnected: 联邦成员未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def queryLookahead(self) -> Union[float, int]:
        """
        查询当前的预览值 (Lookahead).

        返回当前联邦成员生效的预览值。

        :return: 当前预览值（float 或 int）。
        :raises TimeRegulationIsNotEnabled: 当前成员未开启时间调节模式。
        :raises SaveInProgress: 正在进行状态保存。
        :raises RestoreInProgress: 正在进行状态恢复。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 联邦成员未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def registerFederationSynchronizationPoint(
        self,
        label: str,
        tag: Union[bytes, bytearray],
        syncSet: Set[FederateHandle] = None
    ) -> None:
        """
        注册联邦同步点.

        :param label: 同步点的标签名称
        :param tag: 与同步点关联的用户定义数据（通常为字节数组）
        :param syncSet: 参与该同步点的联邦成员句柄集合, 如果为 None 则代表全联邦同步

        :raises InvalidFederateHandle: 无效的联邦成员句柄
        :raises SaveInProgress: 正在保存状态
        :raises RestoreInProgress: 正在恢复状态
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误

        :return: None
        """
        ...
    def registerObjectInstance(
        self, 
        theClass: ObjectClassHandle, 
        theObjectName: Optional[str] = None
    ) -> ObjectInstanceHandle:
        """
        注册（创建）一个新的对象实例.

        :param theClass: 对象类句柄
        :param theObjectName: 对象实例的名称（可选）. 
                             如果提供，必须是已预留或未被占用的名称.
                             如果不提供，RTI 将自动生成一个唯一名称.

        :return: 返回新创建的对象实例句柄 (ObjectInstanceHandle)

        :raises ObjectInstanceNameInUse: 名称已被其他实例占用
        :raises ObjectInstanceNameNotReserved: 名称未被预留（在要求先预留的配置下）
        :raises ObjectClassNotPublished: 该成员未发布此对象类
        :raises ObjectClassNotDefined: 对象类句柄无效
        :raises SaveInProgress: 正在进行保存过程
        :raises RestoreInProgress: 正在进行恢复过程
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部错误
        """
        ...
    def registerObjectInstanceWithRegions(
        self, 
        theClass: ObjectClassHandle, 
        theAttributeRegionPairs: List[Tuple[Iterable[AttributeHandle], Iterable[RegionHandle]]], 
        theObjectInstanceName: Optional[str] = None
    ) -> ObjectInstanceHandle:
        """
        在指定区域内注册对象实例。

        创建一个对象实例，并立即将其属性与特定的 DDM 区域关联。
        只有位于这些区域重叠范围内的订阅者才会发现（Discover）此对象。

        :param theClass: 对象类句柄。
        :param theAttributeRegionPairs: 属性组与区域组的映射关系。
            格式通常为: [([attr1, attr2], [region1]), ([attr3], [region2])]
        :param theObjectInstanceName: 对象实例名称（可选）。
        
        :return: 新创建的对象实例句柄 (ObjectInstanceHandle)。

        :raises ObjectInstanceNameInUse: 名称已被占用。
        :raises ObjectInstanceNameNotReserved: 名称未预留。
        :raises InvalidRegionContext: 区域与维度的上下文不匹配（例如区域维度不在属性所在空间）。
        :raises RegionNotCreatedByThisFederate: 引用了非本地创建的区域。
        :raises AttributeNotPublished: 试图为未发布的属性设置区域。
        :raises ObjectClassNotPublished: 尚未发布该对象类。
        ... (通用异常略)
        """
        ...
    def releaseMultipleObjectInstanceName(self, theObjectNameSet: Set[str]) -> None:
        """
        批量释放已预留的对象实例名称.

        释放之前成功预留的一组对象名称.

        :param theObjectNameSet: 欲释放的对象名称集合
        :raises ObjectInstanceNameNotReserved: 集合中包含未被当前成员预留的名称
        :raises SaveInProgress: 正在进行保存过程
        :raises RestoreInProgress: 正在进行恢复过程
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误
        """
        ...
    def releaseObjectInstanceName(self, theObjectName: str) -> None:
        """
        释放已预留的对象实例名称.

        释放之前成功预留但尚未使用的对象名称，使其可供其他成员使用.

        :param theObjectName: 欲释放的对象名称
        :raises ObjectInstanceNameNotReserved: 该名称未被当前成员预留
        :raises SaveInProgress: 正在进行保存过程
        :raises RestoreInProgress: 正在进行恢复过程
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误
        """
        ...
    def requestAttributeTransportationTypeChange(
        self, 
        theObject: ObjectInstanceHandle, 
        theAttributes: Set[AttributeHandle], 
        theType: TransportationType
    ) -> None:
        """
        请求更改属性的传输类型.

        :param theObject: 对象实例句柄.
        :param theAttributes: 需要更改传输类型的属性句柄集合.
        :param theType: 目标传输类型。
                        可选值：0 或 "BEST_EFFORT" (不可靠传输)
                            1 或 "RELIABLE" (可靠传输)

        :return: None

        :raises AttributeAlreadyBeingChanged: 属性传输类型正处于更改过程中.
        :raises AttributeNotOwned: 当前成员不拥有这些属性的所有权.
        :raises AttributeNotDefined: 属性句柄无效.
        :raises ObjectInstanceNotKnown: 对象实例不存在.
        :raises InvalidTransportationType: 传输类型无效.
        :raises SaveInProgress: 正在进行保存过程.
        :raises RestoreInProgress: 正在进行恢复过程.
        :raises FederateNotExecutionMember: 联邦成员不是执行成员.
        :raises NotConnected: 联邦成员未连接.
        :raises RTIinternalError: RTI 内部错误.
        """
        ...
    def requestAttributeValueUpdate(
        self, 
        theObjectOrClass: Union[ObjectClassHandle, ObjectInstanceHandle], 
        attributeList: Set[AttributeHandle], 
        userTag: bytes
    ) -> None:
        """
        请求更新属性值.
        
        请求 RTI 协调相关联邦成员重新发送（更新）特定的属性数据.

        :param theObjectOrClass: 目标对象类句柄 或 对象实例句柄.
        :param attributeList: 请求更新的属性句柄集合.
        :param userTag: 用户定义的元数据（字节流）.
        
        :return: None

        :raises AttributeNotDefined: 属性未定义.
        :raises ObjectInstanceNotKnown: 传入实例句柄但找不到对应实例.
        :raises ObjectClassNotDefined: 传入类句柄但找不到对应类定义.
        :raises SaveInProgress: 正在进行保存过程.
        :raises RestoreInProgress: 正在进行恢复过程.
        :raises FederateNotExecutionMember: 联邦成员不是执行成员.
        :raises NotConnected: 联邦成员未连接.
        :raises RTIinternalError: RTI 内部错误.
        """
        ...
    def requestAttributeValueUpdateWithRegions(
        self, 
        theClass: ObjectClassHandle, 
        theAttributeRegionPairs: List[Tuple[Iterable[AttributeHandle], Iterable[RegionHandle]]], 
        userTag: bytes
    ) -> None:
        """
        通过指定区域请求对象类属性更新。

        该请求仅会递送给那些发布了指定属性，且其属性关联区域与你在此指定的区域
        存在重叠的联邦成员。这可以有效减少大规模仿真中不必要的更新请求。

        :param theClass: 目标对象类句柄。
        :param theAttributeRegionPairs: 属性组与区域组的映射关系列表。
                                       格式: [([attr1, attr2], [reg1]), ...]
        :param userTag: 用户自定义标签（bytes/bytearray），将原样传递给发布者。
        :return: None

        :raises InvalidRegionContext: 区域维度与属性所在的路由空间不匹配。
        :raises RegionNotCreatedByThisFederate: 引用了非本地创建的区域
        :raises InvalidRegion: 区域句柄无效
        :raises AttributeNotDefined: 属性句柄无效
        :raises ObjectClassNotDefined: 对象类句柄无效
        :raises SaveInProgress: 正在进行保存过程
        :raises RestoreInProgress: 正在进行恢复过程
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误
        """
        ...
    def requestFederationRestore(self, label: str) -> None:
        """
        请求联邦恢复.

        请求 RTI 将整个联邦恢复到指定的保存点状态.

        :param label: 之前保存时使用的标签名称
        :raises SaveInProgress: 正在进行保存过程
        :raises RestoreInProgress: 正在进行恢复过程
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误

        :return: None
        """
        ...
    def requestFederationSave(
        self,
        label: str,
        theTime: Optional[Union[float, int]] = None
    ) -> None:
        """
        请求联邦保存.

        :param label: 保存点的标签名称
        :param theTime: 请求进行保存的逻辑时间. 若为 HLAfloat64Time 则传入 float, 若为 HLAinteger64Time 则传入 int. 如果为 None 则立即请求保存

        :raises LogicalTimeAlreadyPassed: 逻辑时间已经过去
        :raises InvalidLogicalTime: 无效的逻辑时间
        :raises FederateUnableToUseTime: 联邦成员无法使用该时间
        :raises SaveInProgress: 正在保存状态
        :raises RestoreInProgress: 正在恢复状态
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误

        :return: None
        """
        ...
    def requestInteractionTransportationTypeChange(
        self, 
        theInteraction: InteractionClassHandle, 
        theType: TransportationType
    ) -> None:
        """
        请求更改交互类的传输类型.

        :param theInteraction: 交互类句柄.
        :param theType: 目标传输类型。
                        可选值：0 或 "BEST_EFFORT" (不可靠传输)
                               1 或 "RELIABLE" (可靠传输)

        :return: None

        :raises InteractionClassAlreadyBeingChanged: 该交互类正处于传输类型更改过程中.
        :raises InteractionClassNotPublished: 当前成员未发布该交互类.
        :raises InteractionClassNotDefined: 交互类句柄无效.
        :raises InvalidTransportationType: 传输类型无效.
        :raises SaveInProgress: 正在进行保存过程.
        :raises RestoreInProgress: 正在进行恢复过程.
        :raises FederateNotExecutionMember: 联邦成员不是执行成员.
        :raises NotConnected: 联邦成员未连接.
        :raises RTIinternalError: RTI 内部错误.
        """
        ...
    def reserveMultipleObjectInstanceName(self, theObjectNameSet: Set[str]) -> None:
        """
        批量预留对象实例名称.
        
        请求 RTI 预留一组名称。RTI 将通过回调告知哪些名称预留成功，哪些失败.

        :param theObjectNameSet: 欲预留的对象名称集合
        :raises IllegalName: 集合中包含非法名称或名称已被占用
        :raises NameSetWasEmpty: 传入的名称集合为空
        :raises SaveInProgress: 正在进行保存过程
        :raises RestoreInProgress: 正在进行恢复过程
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误
        """
        ...
    def reserveObjectInstanceName(self, theObjectName: str) -> None:
        """
        预留对象实例名称.
        
        请求 RTI 确保该名称在联邦中唯一并归当前成员所有. 
        结果将通过 FederateAmbassador.objectInstanceNameReservationSucceeded/Failed 回调返回.

        :param theObjectName: 欲预留的对象名称
        :raises IllegalName: 名称格式非法或已被占用
        :raises SaveInProgress: 正在进行保存过程
        :raises RestoreInProgress: 正在进行恢复过程
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误
        """
        ...
    def resignFederationExecution(
        self,
        resignAction: Literal[
            "UNCONDITIONALLY_DIVEST_ATTRIBUTES",
            "DELETE_OBJECTS",
            "CANCEL_PENDING_OWNERSHIP_ACQUISITIONS",
            "DELETE_OBJECTS_THEN_DIVEST",
            "CANCEL_THEN_DELETE_THEN_DIVEST",
            "NO_ACTION"
        ]
    ) -> None:
        """
        退出联邦执行.

        :param resignAction: 退出时的动作类型, 定义了如何处理该成员拥有的实例和属性
        :raises InvalidResignAction: 无效的退出动作
        :raises OwnershipAcquisitionPending: 尚有未完成的所有权获取请求
        :raises FederateOwnsAttributes: 联邦成员仍拥有属性
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises CallNotAllowedFromWithinCallback: 在回调函数内部尝试调用此方法
        :raises RTIinternalError: RTI 内部发生错误

        :return: None
        """
        ...
    def retract(self, theHandle: MessageRetractionHandle) -> None:
        """
        撤回已发送的消息.

        请求 RTI 撤回之前通过 updateAttributeValues 或 sendInteraction 发送的 
        TSO 消息。撤回请求是否成功取决于该消息的时间戳以及联邦当前的时间进度。

        :param theHandle: 消息撤回句柄。
                          该句柄是在发送 TSO 消息时由 RTI 返回的。
        :return: None

        :raises MessageCanNoLongerBeRetracted: 消息已无法撤回（通常是因为时间已推进，
                                             消息可能已被递送并过了撤回期限）。
        :raises InvalidMessageRetractionHandle: 提供的句柄无效或已过期。
        :raises TimeRegulationIsNotEnabled: 当前成员未开启时间调节模式（非调节成员不能撤回消息）。
        :raises SaveInProgress: 联邦正在进行状态保存。
        :raises RestoreInProgress: 联邦正在进行状态恢复。
        :raises FederateNotExecutionMember: 联邦成员不再是当前执行的成员。
        :raises NotConnected: 联邦成员未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def sendInteraction(
        self, 
        theInteraction: InteractionClassHandle, 
        theParameters: Dict[ParameterHandle, bytes], 
        userTag: bytes, 
        theTime: Optional[Union[float, int]] = None
    ) -> Optional[MessageRetractionHandle]:
        """
        发送交互（消息）.

        :param theInteraction: 交互类句柄
        :param theParameters: 参数句柄与对应二进制数据的字典
        :param userTag: 用户定义的元数据（字节流）
        :param theTime: 逻辑时间（可选）, 类型取决于联邦的时间管理配置.
                        如果提供, 交互将作为 TSO 消息发送并返回撤回句柄;
                        如果不提供, 交互将作为 RO 消息发送.

        :return: TSO 模式下返回 MessageRetractionHandle, 否则返回 None.

        :raises InvalidLogicalTime: 逻辑时间无效
        :raises InteractionClassNotPublished: 当前成员未发布该交互类
        :raises InteractionClassNotDefined: 交互类句柄无效
        :raises InteractionParameterNotDefined: 参数句柄无效
        :raises SaveInProgress: 正在进行保存过程
        :raises RestoreInProgress: 正在进行恢复过程
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部错误
        """
        ...
    def sendInteractionWithRegions(
        self, 
        theInteraction: InteractionClassHandle, 
        theParameters: Dict[ParameterHandle, bytes], 
        theRegions: Iterable[RegionHandle], 
        userTag: bytes, 
        theTime: Optional[Union[float, int]] = None
    ) -> Optional[MessageRetractionHandle]:
        """
        通过指定区域发送交互。

        该交互将根据指定的区域进行过滤。只有当接收方的订阅区域与 theRegions 
        存在重叠时，RTI 才会分发此交互。

        :param theInteraction: 交互类句柄。
        :param theParameters: 参数句柄到字节数据的映射字典。
        :param theRegions: 关联的区域句柄集合（例如 [region1]）。
        :param userTag: 用户自定义标签数据（bytearray/bytes）。
        :param theTime: 逻辑时间。如果提供，交互将作为 TSO 消息发送；
                        如果不提供，交互将作为 RO 消息发送。
        
        :return: 如果提供了 theTime，返回消息撤回句柄 (MessageRetractionHandle)；
                 否则返回 None。

        :raises InvalidLogicalTime: 提供的逻辑时间无效。
        :raises InvalidRegionContext: 区域维度与交互类的路由空间不匹配。
        :raises RegionNotCreatedByThisFederate: 引用了非本地创建的区域。
        :raises InteractionClassNotPublished: 尚未发布该交互类。
        :raises SaveInProgress: 正在进行保存过程
        :raises RestoreInProgress: 正在进行恢复过程
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误
        """
        ...
    def setAutomaticResignDirective(self, resignAction: Union[int, str]) -> None:
        """
        设置自动退出指令。

        定义当该成员意外从联邦丢失（断连）时，RTI 应自动执行的操作。
        
        常见选项包括：
        - "UNPUBLISH_OBJECTS": 取消发布所有对象类。
        - "DELETE_OBJECTS": 删除所有拥有的对象实例。
        - "RELEASE_ATTRIBUTES": 释放所有拥有的属性所有权。
        - "DELETE_OBJECTS_THEN_RELEASE_ATTRIBUTES": 先删除对象，再释放剩余所有权。
        - "NO_ACTION": 不采取任何自动清理行动。

        :param resignAction: 退出动作，支持字符串名称或对应的枚举整数。
        :return: None

        :raises InvalidResignAction: 提供的退出动作标识符无效。
        :raises FederateNotExecutionMember: 联邦成员不是执行成员。
        :raises NotConnected: 未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def setRangeBounds(
        self, 
        theRegion: RegionHandle, 
        theDimension: DimensionHandle, 
        theRange: Tuple[int, int]
    ) -> None:
        """
        设置指定区域在特定维度上的范围边界。

        注意：设置后必须调用 commitRegionModifications 才能使更改在联邦中生效。

        :param theRegion: 区域句柄。
        :param theDimension: 维度句柄。
        :param theRange: 包含 (lower, upper) 的无符号整数元组。

        :raises InvalidRegion: 区域无效。
        :raises RegionNotCreatedByThisFederate: 只能修改由自己创建的区域。
        :raises RegionDoesNotContainSpecifiedDimension: 该区域不包含此维度。
        :raises SaveInProgress: 正在进行保存过程.
        :raises RestoreInProgress: 正在进行恢复过程.
        :raises FederateNotExecutionMember: 联邦成员不是执行成员.
        :raises NotConnected: 联邦成员未连接.
        :raises RTIinternalError: RTI 内部错误.
        """
        ...
    def subscribeInteractionClass(
        self, 
        theInteraction: InteractionClassHandle, 
        active: bool = True
    ) -> None:
        """
        订阅交互类.

        告知 RTI 联邦成员希望接收该类型的交互（消息）.

        :param theInteraction: 交互类句柄
        :param active: 是否激活订阅（默认为 True）. 若为 False, 则建立订阅关系但不接收回调.

        :raises InteractionClassNotDefined: 交互类未定义
        :raises FederateServiceInvocationsAreBeingReportedViaMOM: 该服务正通过 MOM 报告
        :raises SaveInProgress: 正在进行保存过程
        :raises RestoreInProgress: 正在进行恢复过程
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误
        """
        ...
    def subscribeInteractionClassWithRegions(
        self, 
        theInteraction: InteractionClassHandle, 
        theRegions: Iterable[RegionHandle], 
        active: bool = True
    ) -> None:
        """
        通过指定区域订阅交互类。

        只有当发送方发送交互时指定的区域与此处订阅的区域有重叠时，
        该联邦成员才会收到 receiveInteraction 回调。

        :param theInteraction: 交互类句柄。
        :param theRegions: 区域句柄集合（例如 [region1, region2]）。
        :param active: 是否激活订阅（True 为接收数据，False 为仅声明兴趣）。
        :return: None

        :raises FederateServiceInvocationsAreBeingReportedViaMOM: 服务调用正在通过 MOM 报告。
        :raises InvalidRegionContext: 区域维度与该交互类所在的路由空间不匹配。
        :raises RegionNotCreatedByThisFederate: 引用了非本地创建的区域。
        :raises InvalidRegion: 区域句柄无效。
        :raises InteractionClassNotDefined: 交互类句柄无效。
        :raises SaveInProgress: 正在进行保存过程
        :raises RestoreInProgress: 正在进行恢复过程
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误
        """
        ...
    def subscribeObjectClassAttributes(
        self, 
        theClass: ObjectClassHandle, 
        attributeList: Set[AttributeHandle], 
        active: bool = True, 
        updateRateDesignator: str = ""
    ) -> None:
        """
        订阅指定对象类的属性.

        告知 RTI 联邦成员对这些属性的更新感兴趣.

        :param theClass: 对象类句柄
        :param attributeList: 想要订阅的属性句柄集合
        :param active: 是否激活订阅（默认为 True）. 若为 False, 则仅保留订阅关系但不接收发现和更新
        :param updateRateDesignator: 更新速率标识符（可选）. 用于指定数据过滤的速率限制

        :raises AttributeNotDefined: 属性未定义
        :raises ObjectClassNotDefined: 对象类未定义
        :raises InvalidUpdateRateDesignator: 无效的更新速率标识符
        :raises SaveInProgress: 正在进行保存过程
        :raises RestoreInProgress: 正在进行恢复过程
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误

        :return: None
        """
        ...
    def subscribeObjectClassAttributesWithRegions(
        self, 
        theClass: ObjectClassHandle, 
        theAttributeRegionPairs: List[Tuple[Iterable[AttributeHandle], Iterable[RegionHandle]]], 
        active: bool = True, 
        updateRateDesignator: str = ""
    ) -> None:
        """
        通过指定区域订阅对象类属性 (DDM 订阅).

        仅当对象实例的属性落入指定的区域范围内（与发布者的区域有重叠）时，
        该联邦成员才会收到发现对象及属性更新的回调。

        :param theClass: 目标对象类句柄。
        :param theAttributeRegionPairs: 属性组与区域组的映射关系列表。
                                       格式: [([attr1, attr2], [reg1]), ([attr3], [reg2, reg3])]
        :param active: 是否激活订阅。若为 False，则只记录兴趣但不接收数据（Passive Subscription）。
        :param updateRateDesignator: 更新速率标识符。用于请求特定的分发频率。
        :return: None

        :raises InvalidRegionContext: 区域维度与属性所在的路由空间不匹配。
        :raises RegionNotCreatedByThisFederate: 引用了非本地创建的区域。
        :raises InvalidRegion: 区域句柄无效。
        :raises AttributeNotDefined: 属性句柄无效。
        :raises ObjectClassNotDefined: 对象类句柄无效。
        :raises InvalidUpdateRateDesignator: 更新速率标识符不符合 FOM 定义。
        :raises SaveInProgress: 联邦正在进行状态保存。
        :raises RestoreInProgress: 联邦正在进行状态恢复。
        :raises FederateNotExecutionMember: 联邦成员不再是当前执行的成员。
        :raises NotConnected: 联邦成员未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def synchronizationPointAchieved(
        self,
        label: str,
        successful: bool = True
    ) -> None:
        """
        确认已到达同步点.

        :param label: 同步点的标签名称
        :param successful: 是否成功到达该同步点

        :raises SynchronizationPointLabelNotAnnounced: 同步点标签尚未公布
        :raises SaveInProgress: 正在保存状态
        :raises RestoreInProgress: 正在恢复状态
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误

        :return: None
        """
        ...
    def timeAdvanceRequest(self, theTime: Union[float, int]) -> None:
        """
        请求推进逻辑时间 (TAR).

        申请将当前逻辑时间推进到指定的绝对时间 `theTime`。
        
        该请求是异步的。在调用此方法后，成员进入“推进中”状态（Advancing State）。
        RTI 会负责收集联邦中所有调节成员的进度。只有当 RTI 确定没有任何时间戳
        小于或等于 `theTime` 的消息会产生时，才会通过 `timeAdvanceGrant` 回调批准此请求。
        
        在批准之前，所有时间戳 <= `theTime` 的 TSO 消息都会通过回调递交给成员。

        :param theTime: 目标逻辑时间（绝对值）。
        :return: None

        :raises LogicalTimeAlreadyPassed: 目标时间小于或等于当前逻辑时间（严禁回到过去）。
        :raises InvalidLogicalTime: 目标时间在当前时间工厂定义的范围之外或格式无效。
        :raises InTimeAdvancingState: 已经有一个挂起的时间推进请求（TAR/TARA/NMR 等），必须等待 Grant。
        :raises RequestForTimeRegulationPending: 正在处理开启时间调节的请求，此时不能推进时间。
        :raises RequestForTimeConstrainedPending: 正在处理开启时间受限的请求，此时不能推进时间。
        :raises SaveInProgress: 联邦正在进行状态保存。
        :raises RestoreInProgress: 联邦正在进行状态恢复。
        :raises FederateNotExecutionMember: 该成员已不再是当前联邦执行体的成员。
        :raises NotConnected: 联邦成员尚未连接到 RTI 基础设施。
        :raises RTIinternalError: RTI 内部发生不可恢复的错误。
        """
        ...
    def timeAdvanceRequestAvailable(self, theTime: Union[float, int]) -> None:
        """
        请求推进逻辑时间（且允许处理可用消息）(TARA).

        这是 `timeAdvanceRequest` 的一个变体。它同样请求推进到 `theTime`。
        
        区别在于：如果 RTI 内部已经缓存了一些 TSO 消息，即使 RTI 暂时还不能确定是否
        会有更早的消息产生（即还不能 Grant 到 theTime），它也会尽可能地先将这些
        “已可用”的消息递送给联邦成员。这在某些高并发或存在复杂因果关系的联邦中
        能显著提高消息处理效率，防止死锁。

        :param theTime: 目标逻辑时间（绝对值）。
        :return: None

        :raises LogicalTimeAlreadyPassed: 目标时间小于或等于当前逻辑时间。
        :raises InvalidLogicalTime: 目标时间无效。
        :raises InTimeAdvancingState: 已经有一个挂起的时间推进请求。
        :raises RequestForTimeRegulationPending: 正在处理开启时间调节的请求。
        :raises RequestForTimeConstrainedPending: 正在处理开启时间受限的请求。
        :raises SaveInProgress: 联邦正在进行状态保存。
        :raises RestoreInProgress: 联邦正在进行状态恢复。
        :raises FederateNotExecutionMember: 联邦成员不再是当前执行的成员。
        :raises NotConnected: 联邦成员未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def unassociateRegionsForUpdates(
        self, 
        theObject: ObjectInstanceHandle, 
        theAttributeRegionPairs: List[Tuple[Iterable[AttributeHandle], Iterable[RegionHandle]]]
    ) -> None:
        """
        取消对象属性与更新区域的关联。

        解除属性与 DDM 区域的绑定。取消后，这些属性将不再受这些区域的过滤限制。
        如果属性不再关联任何区域，它将变回普通的“全局可见”更新模式（取决于订阅者的 DDM 配置）。

        :param theObject: 目标对象实例句柄。
        :param theAttributeRegionPairs: 要解除绑定的属性与区域映射关系。
        :return: None

        :raises InvalidRegionContext: 区域维度与属性所在的路由空间不匹配。
        :raises RegionNotCreatedByThisFederate: 引用了非本地创建的区域。
        :raises InvalidRegion: 区域句柄无效。
        :raises AttributeNotDefined: 属性句柄无效。
        :raises ObjectInstanceNotKnown: 对象实例不存在。
        :raises SaveNotInProgress: 当前没有正在进行的联邦保存
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误
        """
        ...
    def unconditionalAttributeOwnershipDivestiture(
        self, 
        theObject: ObjectInstanceHandle, 
        theAttributes: Set[AttributeHandle]
    ) -> None:
        """
        无条件放弃属性所有权.

        强制放弃指定对象实例属性的所有权。放弃后，这些属性将处于“无人拥有”状态，
        直到其他成员请求获取它们。

        :param theObject: 对象实例句柄.
        :param theAttributes: 要放弃所有权的属性句柄集合.

        :return: None

        :raises AttributeNotOwned: 当前成员不拥有其中某些属性的所有权.
        :raises AttributeNotDefined: 属性句柄无效.
        :raises ObjectInstanceNotKnown: 对象实例不存在.
        :raises SaveInProgress: 正在进行保存过程.
        :raises RestoreInProgress: 正在进行恢复过程.
        :raises FederateNotExecutionMember: 联邦成员不是执行成员.
        :raises NotConnected: 联邦成员未连接.
        :raises RTIinternalError: RTI 内部错误.
        """
        ...
    def unpublishInteractionClass(
        self, 
        theInteraction: InteractionClassHandle
    ) -> None:
        """
        取消发布交互类.

        告知 RTI 联邦成员将不再发送该类型的交互.

        :param theInteraction: 交互类句柄
        :raises InteractionClassNotDefined: 交互类未定义
        :raises SaveInProgress: 正在进行保存过程
        :raises RestoreInProgress: 正在进行恢复过程
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误
        """
        ...
    def unpublishObjectClass(self, theClass: ObjectClassHandle) -> None:
        """
        取消发布指定对象类.

        告知 RTI 联邦成员将不再负责该对象类下所有属性的更新.

        :param theClass: 要取消发布的对象类句柄

        :raises OwnershipAcquisitionPending: 尚有所有权获取请求未完成
        :raises ObjectClassNotDefined: 对象类未定义
        :raises SaveInProgress: 正在进行保存过程
        :raises RestoreInProgress: 正在进行恢复过程
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误

        :return: None
        """
        ...
    def unpublishObjectClassAttributes(
        self, 
        theClass: ObjectClassHandle, 
        attributeList: Set[AttributeHandle]
    ) -> None:
        """
        取消发布指定对象类的特定属性.

        告知 RTI 联邦成员将不再负责更新这些特定属性.

        :param theClass: 对象类句柄
        :param attributeList: 要取消发布的属性句柄集合

        :raises OwnershipAcquisitionPending: 尚有所有权获取请求未完成
        :raises AttributeNotDefined: 属性未定义
        :raises ObjectClassNotDefined: 对象类未定义
        :raises SaveInProgress: 正在进行保存过程
        :raises RestoreInProgress: 正在进行恢复过程
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误

        :return: None
        """
        ...
    def unsubscribeInteractionClass(
        self, 
        theInteraction: InteractionClassHandle
    ) -> None:
        """
        取消订阅交互类.

        告知 RTI 联邦成员不再对该类型的交互感兴趣.

        :param theInteraction: 交互类句柄
        :raises InteractionClassNotDefined: 交互类未定义
        :raises SaveInProgress: 正在进行保存过程
        :raises RestoreInProgress: 正在进行恢复过程
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误
        """
        ...
    def unsubscribeInteractionClassWithRegions(
        self, 
        theInteraction: InteractionClassHandle, 
        theRegions: Iterable[RegionHandle]
    ) -> None:
        """
        取消带区域的交互类订阅。

        解除交互类与特定 DDM 区域的订阅关联。

        :param theInteraction: 交互类句柄。
        :param theRegions: 要取消关联的区域句柄集合。
        :return: None

        :raises RegionNotCreatedByThisFederate: 引用了非本地创建的区域。
        :raises InvalidRegion: 区域句柄无效。
        :raises InteractionClassNotDefined: 交互类句柄无效。
        :raises SaveInProgress: 正在进行保存过程
        :raises RestoreInProgress: 正在进行恢复过程
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误
        """
        ...
    def unsubscribeObjectClass(self, theClass: ObjectClassHandle) -> None:
        """
        取消订阅指定对象类.

        告知 RTI 联邦成员不再对该对象类的任何属性更新或实例发现感兴趣.

        :param theClass: 要取消订阅的对象类句柄

        :raises ObjectClassNotDefined: 对象类未定义
        :raises SaveInProgress: 正在进行保存过程
        :raises RestoreInProgress: 正在进行恢复过程
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误

        :return: None
        """
        ...
    def unsubscribeObjectClassAttributes(
        self, 
        theClass: ObjectClassHandle, 
        attributeList: Set[AttributeHandle]
    ) -> None:
        """
        取消订阅指定对象类的特定属性.

        告知 RTI 联邦成员不再对这些特定属性的更新感兴趣.

        :param theClass: 对象类句柄
        :param attributeList: 要取消订阅的属性句柄集合

        :raises AttributeNotDefined: 属性未定义
        :raises ObjectClassNotDefined: 对象类未定义
        :raises SaveInProgress: 正在进行保存过程
        :raises RestoreInProgress: 正在进行恢复过程
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部发生错误

        :return: None
        """
        ...
    def unsubscribeObjectClassAttributesWithRegions(
        self, 
        theClass: ObjectClassHandle, 
        theAttributeRegionPairs: List[Tuple[Iterable[AttributeHandle], Iterable[RegionHandle]]]
    ) -> None:
        """
        取消带区域的对象类属性订阅。

        解除特定属性与特定区域的订阅关联。注意，这必须与订阅时的属性-区域对精确匹配。

        :param theClass: 目标对象类句柄。
        :param theAttributeRegionPairs: 要取消关联的属性组与区域组映射列表。
        :return: None

        :raises RegionNotCreatedByThisFederate: 引用了非本地创建的区域。
        :raises InvalidRegion: 区域句柄无效。
        :raises AttributeNotDefined: 属性句柄无效。
        :raises ObjectClassNotDefined: 对象类句柄无效。
        :raises SaveInProgress: 状态保存中。
        :raises RestoreInProgress: 状态恢复中。
        :raises FederateNotExecutionMember: 非执行成员。
        :raises NotConnected: 未连接。
        :raises RTIinternalError: RTI 内部错误。
        """
        ...
    def updateAttributeValues(
        self, 
        theObject: ObjectInstanceHandle, 
        theAttributes: Dict[AttributeHandle, bytes], 
        userTag: bytes, 
        theTime: Optional[Union[float, int]] = None
    ) -> Optional[MessageRetractionHandle]:
        """
        更新对象实例的属性值.

        :param theObject: 目标对象实例句柄
        :param theAttributes: 属性句柄与对应二进制数据的字典
        :param userTag: 用户定义的元数据（字节流）
        :param theTime: 逻辑时间（可选）, 若为 HLAfloat64Time 则传入 float, 若为 HLAinteger64Time 则传入 int.
                        如果提供, 更新将作为 TSO（时间戳排序）消息发送;
                        如果不提供, 更新将作为 RO（接收顺序）消息发送.

        :return: 如果提供了 theTime, 返回撤回句柄 (MessageRetractionHandle); 否则返回 None.

        :raises InvalidLogicalTime: 逻辑时间无效（如早于当前 GALT）
        :raises AttributeNotOwned: 当前成员不拥有某些属性的所有权
        :raises AttributeNotDefined: 属性句柄无效
        :raises ObjectInstanceNotKnown: 对象实例不存在或已被删除
        :raises SaveInProgress: 正在进行保存过程
        :raises RestoreInProgress: 正在进行恢复过程
        :raises FederateNotExecutionMember: 联邦成员不是执行成员
        :raises NotConnected: 联邦成员未连接
        :raises RTIinternalError: RTI 内部错误
        """
        ...

class RTIinternalError:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class RegionDoesNotContainSpecifiedDimension:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class RegionHandle:
    def encode(self, *args, **kwargs) -> Any: ...
    def isValid(self, *args, **kwargs) -> Any: ...

class RegionInUseForUpdateOrSubscription:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class RegionNotCreatedByThisFederate:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class RequestForTimeConstrainedPending:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class RequestForTimeRegulationPending:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class RestoreInProgress:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class RestoreNotInProgress:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class RestoreNotRequested:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

SAVE_TIME_CANNOT_BE_HONORED: int
SUPPORT_SERVICES: int
SYNCHRONIZATION_POINT_LABEL_NOT_UNIQUE: int
SYNCHRONIZATION_SET_MEMBER_NOT_JOINED: int
class SaveInProgress:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class SaveNotInProgress:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class SaveNotInitiated:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class SpecifiedSaveLabelDoesNotExist:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class SynchronizationPointLabelNotAnnounced:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

TIMESTAMP: int
TIME_MANAGEMENT: int
class TimeConstrainedAlreadyEnabled:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class TimeConstrainedIsNotEnabled:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class TimeRegulationAlreadyEnabled:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class TimeRegulationIsNotEnabled:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

UNCONDITIONALLY_DIVEST_ATTRIBUTES: int
class UnableToPerformSave:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class UnknownName:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

class UnsupportedCallbackModel:
    def add_note(self, *args, **kwargs) -> Any: ...
    def args(self, *args, **kwargs) -> Any: ...
    def with_traceback(self, *args, **kwargs) -> Any: ...

