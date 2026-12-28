#include <CoreFoundation/CoreFoundation.h>
#include <IOKit/IOKitLib.h>
#include <IOKit/IOCFPlugIn.h>
#include <IOKit/usb/IOUSBLib.h>
#include <stdio.h>
#include <unistd.h>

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
    IOReturn r0 = (*intf)->SetConfiguration(intf, 0);
    printf("SetConfiguration(0): 0x%x\n", r0);
    usleep(200000);
    IOReturn r1 = (*intf)->SetConfiguration(intf, 1);
    printf("SetConfiguration(1): 0x%x\n", r1);
    (*intf)->USBDeviceClose(intf); (*intf)->Release(intf);
    return 0;
}
