"""Allowlisted, aligned native 32-bit MMIO, including read-only mappings.

Never use struct.pack_into for MMIO: CPython can issue byte stores.
The companion AArch64 .so uses volatile u32 and explicit DSB SY.
"""
from contextlib import ExitStack
import ctypes as C
import mmap
import os
from pathlib import Path


class Buffer(C.Structure):
    _fields_ = [('buf', C.c_void_p), ('obj', C.c_void_p),
                ('len', C.c_ssize_t), ('itemsize', C.c_ssize_t),
                ('readonly', C.c_int), ('ndim', C.c_int),
                ('format', C.c_void_p), ('shape', C.c_void_p),
                ('strides', C.c_void_p), ('suboffsets', C.c_void_p),
                ('internal', C.c_void_p)]


get_buffer = C.pythonapi.PyObject_GetBuffer
get_buffer.argtypes = [C.py_object, C.POINTER(Buffer), C.c_int]
get_buffer.restype = C.c_int
release_buffer = C.pythonapi.PyBuffer_Release
release_buffer.argtypes = [C.POINTER(Buffer)]
release_buffer.restype = None


class Mmio32:
    def __init__(self, registers, writable=False):
        self.registers = frozenset(registers)
        if any(addr & 3 for addr in self.registers):
            raise ValueError('Unaligned MMIO address')
        self.writable = writable
        self.pages = {}
        self.stack = ExitStack()
        lib = C.CDLL(str(Path(__file__).with_name('pro5-mmio32.so')))
        self.load = lib.pro5_mmio_read32
        self.load.argtypes = [C.c_void_p]
        self.load.restype = C.c_uint32
        self.store = lib.pro5_mmio_write32
        self.store.argtypes = [C.c_void_p, C.c_uint32]
        self.store.restype = None

    def __enter__(self):
        self.fd = os.open('/dev/mem', (os.O_RDWR if self.writable else os.O_RDONLY) | os.O_SYNC)
        self.stack.callback(os.close, self.fd)
        return self

    def __exit__(self, *args):
        return self.stack.__exit__(*args)

    def pointer(self, address):
        if address not in self.registers:
            raise ValueError(f'MMIO address not allowlisted: {address:#x}')
        base = address & ~4095
        if base not in self.pages:
            prot = mmap.PROT_READ | (mmap.PROT_WRITE if self.writable else 0)
            mem = self.stack.enter_context(mmap.mmap(
                self.fd, 4096, flags=mmap.MAP_SHARED, prot=prot, offset=base))
            view = Buffer()
            get_buffer(mem, C.byref(view), 0)
            self.stack.callback(release_buffer, C.byref(view))
            self.pages[base] = view
        return self.pages[base].buf + (address & 4095)

    def read(self, address):
        return self.load(self.pointer(address))

    def write(self, address, value):
        if not self.writable:
            raise PermissionError('Read-only MMIO session')
        if not 0 <= value <= 0xffffffff:
            raise ValueError('Value outside u32')
        self.store(self.pointer(address), value)
