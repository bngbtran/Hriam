"""Khoá chung khi nạp mô hình.

transformers không an toàn khi nhiều luồng cùng import và from_pretrained: import dở dang báo "cannot import name", và trọng số
kẹt ở "meta tensor" làm mọi lần nạp sau đó cũng lỗi. Mọi adapter phải giữ khoá này trong lúc nạp.
"""
import threading

LOAD_LOCK = threading.Lock()
