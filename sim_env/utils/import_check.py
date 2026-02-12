try:
    import numba as nb
    NUMBA_AVAILABLE = True
    def njit_wrapper(*args, **kwargs):
        return nb.njit(*args, **kwargs)
    print("Using Numba JIT Acceleration")
except ImportError:
    NUMBA_AVAILABLE = False
    class MockNumba:
        def __init__(self, *args, **kwargs): pass
        def __call__(self, func): return func
    def njit_wrapper(*args, **kwargs):
        return MockNumba(*args, **kwargs)
    print("Using Vanilla Python Implementation")

# import sys
# from unittest.mock import MagicMock
# from enum import IntEnum
# from collections import namedtuple
# def patch_rocketmq():
#     class MockMessage:
#         def __init__(self, *args, **kwargs): pass
#         def set_keys(self, *args, **kwargs): pass
#         def set_tags(self, *args, **kwargs): pass
#         def set_body(self, *args, **kwargs): pass
#     MockSendResult = namedtuple('SendResult', ['status', 'msg_id', 'offset'])
#     class MockSendStatus(IntEnum):
#         OK = 0
#         FLUSH_DISK_TIMEOUT = 1
#         FLUSH_SLAVE_TIMEOUT = 2
#         SLAVE_NOT_AVAILABLE = 3
#     class MockTransactionStatus(IntEnum):
#         COMMIT = 0
#         ROLLBACK = 1
#         UNKNOWN = 2
#     class MockConsumeStatus(IntEnum):
#         CONSUME_SUCCESS = 0
#         RECONSUME_LATER = 1
#     class MockProducer:
#         def __init__(self, *args, **kwargs): pass
#         def start(self): pass
#         def shutdown(self): pass
#         def set_name_server_address(self, *args, **kwargs): pass
#         def send_sync(self, *args, **kwargsmsg):
#             return MockSendResult(MockSendStatus.OK, "mock_msg_id", 0)
#     class MockPushConsumer(object):
#         def __init__(self, *args, **kwargs): pass
#         def set_message_model(self, *args, **kwargs): pass
#         def start(self): pass
#         def shutdown(self): pass
#         def set_name_server_address(self, *args, **kwargs): pass
#         def subscribe(self, *args, **kwargs): pass

#     mock_client = MagicMock()
#     mock_client.Message = MockMessage
#     mock_client.SendStatus = MockSendStatus
#     mock_client.SendResult = MockSendResult
#     mock_client.TransactionStatus = MockTransactionStatus
#     mock_client.ConsumeStatus = MockConsumeStatus
#     mock_client.Producer = MockProducer
#     mock_client.PushConsumer = MockPushConsumer

#     sys.modules["rocketmq"] = MagicMock()
#     sys.modules["rocketmq.client"] = mock_client

# try:
#     import rocketmq.client
#     ROCKETMQ_AVAILABLE = True
#     print("RocketMQ Available")
# except NotImplementedError:
#     patch_rocketmq()
#     ROCKETMQ_AVAILABLE = False
#     print("RocketMQ Not Available")
    