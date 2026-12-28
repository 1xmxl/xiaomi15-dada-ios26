#include <CoreFoundation/CoreFoundation.h>
#include <IOKit/IOKitLib.h>
#include <IOKit/IOCFPlugIn.h>
#include <IOKit/usb/IOUSBLib.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

int main(int argc, char **argv) {
    const char *cmd = argc > 1 ? argv[1] : "oem stop";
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
    IOReturn r0 = (*intf)->SetConfiguration(intf, 0);
    usleep(200000);
    IOReturn r1 = (*intf)->SetConfiguration(intf, 1);
    printf("reconfig: 0x%x -> 0x%x\n", r0, r1);
    usleep(200000);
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
    IOReturn w = (*ii)->WritePipeTO(ii, 2, (void *)cmd, (UInt32)strlen(cmd), 1000, 1000);
    printf("write '%s': 0x%x\n", cmd, w);
    (*ii)->USBInterfaceClose(ii); (*ii)->Release(ii);
    (*intf)->USBDeviceClose(intf); (*intf)->Release(intf);
    return w == kIOReturnSuccess ? 0 : 4;
}
