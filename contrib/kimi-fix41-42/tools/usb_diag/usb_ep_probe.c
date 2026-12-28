#include <CoreFoundation/CoreFoundation.h>
#include <IOKit/IOKitLib.h>
#include <IOKit/IOCFPlugIn.h>
#include <IOKit/usb/IOUSBLib.h>
#include <stdio.h>
#include <string.h>

int main(void) {
    CFMutableDictionaryRef match = IOServiceMatching(kIOUSBDeviceClassName);
    SInt32 vid = 0x18d1, pid = 0xd00d;
    CFDictionarySetValue(match, CFSTR(kUSBVendorID), CFNumberCreate(NULL, kCFNumberSInt32Type, &vid));
    CFDictionarySetValue(match, CFSTR(kUSBProductID), CFNumberCreate(NULL, kCFNumberSInt32Type, &pid));
    io_iterator_t it = 0;
    IOServiceGetMatchingServices(kIOMainPortDefault, match, &it);
    io_service_t dev = IOIteratorNext(it);
    IOObjectRelease(it);
    if (!dev) { printf("device not found\n"); return 1; }
    IOCFPlugInInterface **plug = NULL; SInt32 score = 0;
    IOCreatePlugInInterfaceForService(dev, kIOUSBDeviceUserClientTypeID, kIOCFPlugInInterfaceID, &plug, &score);
    IOObjectRelease(dev);
    IOUSBDeviceInterface320 **intf = NULL;
    (*plug)->QueryInterface(plug, CFUUIDGetUUIDBytes(kIOUSBDeviceInterfaceID320), (LPVOID *)&intf);
    (*plug)->Release(plug);
    if ((*intf)->USBDeviceOpen(intf) != KERN_SUCCESS) { printf("open fail\n"); return 2; }
    IOUSBFindInterfaceRequest req = { kIOUSBFindInterfaceDontCare, kIOUSBFindInterfaceDontCare, kIOUSBFindInterfaceDontCare, kIOUSBFindInterfaceDontCare };
    io_iterator_t iit = 0;
    (*intf)->CreateInterfaceIterator(intf, &req, &iit);
    io_service_t isvc = IOIteratorNext(iit);
    IOObjectRelease(iit);
    IOCFPlugInInterface **ip = NULL;
    IOCreatePlugInInterfaceForService(isvc, kIOUSBInterfaceUserClientTypeID, kIOCFPlugInInterfaceID, &ip, &score);
    IOObjectRelease(isvc);
    IOUSBInterfaceInterface300 **ii = NULL;
    (*ip)->QueryInterface(ip, CFUUIDGetUUIDBytes(kIOUSBInterfaceInterfaceID300), (LPVOID *)&ii);
    (*ip)->Release(ip);
    if ((*ii)->USBInterfaceOpen(ii) != KERN_SUCCESS) { printf("if open fail\n"); return 3; }

    /* First check if stale data is sitting in EP 0x81 IN (500ms timeout) */
    UInt8 buf[512];
    UInt32 len = sizeof(buf);
    IOReturn r = (*ii)->ReadPipeTO(ii, 1, buf, &len, 500, 500);
    printf("pre-read EP 0x81 (pipe 1): rc=0x%x len=%u\n", r, (unsigned)len);
    if (r == kIOReturnSuccess && len > 0) printf("  data: %.*s\n", (int)len, buf);

    /* Now try writing "getvar:version" on EP 0x01 OUT (pipe 2, 1000ms timeout) */
    const char *cmd = "getvar:version";
    IOReturn w = (*ii)->WritePipeTO(ii, 2, (void *)cmd, (UInt32)strlen(cmd), 1000, 1000);
    printf("write EP 0x01 (pipe 2) 'getvar:version': rc=0x%x\n", w);

    /* Now read reply from EP 0x81 IN (pipe 1, 1500ms timeout) */
    len = sizeof(buf);
    r = (*ii)->ReadPipeTO(ii, 1, buf, &len, 1500, 1500);
    printf("post-read EP 0x81 (pipe 1): rc=0x%x len=%u\n", r, (unsigned)len);
    if (r == kIOReturnSuccess && len > 0) printf("  data: %.*s\n", (int)len, buf);

    (*ii)->USBInterfaceClose(ii); (*ii)->Release(ii);
    (*intf)->USBDeviceClose(intf); (*intf)->Release(intf);
    return 0;
}
