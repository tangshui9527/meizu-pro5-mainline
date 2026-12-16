/* Diagnostic MMIO accessor. Build for AArch64; no libc dependency. */
_Static_assert(sizeof(unsigned int) == 4, "32-bit unsigned required");

unsigned int pro5_mmio_read32(const volatile unsigned int *address)
{
    unsigned int value = *address;
    __asm__ volatile("dsb sy" ::: "memory");
    return value;
}

void pro5_mmio_write32(volatile unsigned int *address, unsigned int value)
{
    __asm__ volatile("dsb sy" ::: "memory");
    *address = value;
    __asm__ volatile("dsb sy" ::: "memory");
}
