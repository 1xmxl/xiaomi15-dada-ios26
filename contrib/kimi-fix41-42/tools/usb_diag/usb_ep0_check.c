#include <CoreFoundation/CoreFoundation.h>
#include <IOKit/IOKitLib.h>
#include <IOKit/IOCFPlugIn.h>
#include <IOKit/usb/IOUSBLib.h>
#include <stdio.h>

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
    unsigned char desc[18] = {0};
    IOUSBDevRequestTO req = {0};
    req.bmRequestType = USBmakebmRequestType(kUSBIn, kUSBStandard, kUSBDevice);
    req.bRequest = kUSBRqGetDescriptor;
    req.wValue = (kUSBDeviceDesc << 8);
    req.wIndex = 0;
    req.wLength = sizeof(desc);
    req.pData = desc;
    req.noDataTimeout = 1000;
    req.completionTimeout = 1000;
    IOReturn r = (*intf)->DeviceRequestTO(intf, &req);
    printf("EP0 GET_DESCRIPTOR: rc=0x%x wLenDone=%u\n", r, req.wLenDone);
    /* Also GET_STATUS */
    unsigned char st[2] = {0};
    IOUSBDevRequestTO req2 = {0};
    req2.bmRequestType = USBmakebmRequestType(kUSBIn, kUSBStandard, kUSBDevice);
    req2.bRequest = kUSBRqGetStatus;
    req2.wLength = 2;
    req2.pData = st;
    req2.noDataTimeout = 1000;
    req2.completionTimeout = 1000;
    IOReturn r2 = (*intf)->DeviceRequestTO(intf, &req2);
    printf("EP0 GET_STATUS: rc=0x%x st=%02x%02x\n", r2, st[0], st[1]);
    (*intf)->USBDeviceClose(intf); (*intf)->Release(intf);
    return 0;
}
