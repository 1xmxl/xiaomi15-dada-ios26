#include <CoreFoundation/CoreFoundation.h>
#include <IOKit/IOKitLib.h>
#include <IOKit/IOCFPlugIn.h>
#include <IOKit/usb/IOUSBLib.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int main(int argc, char **argv) {
    int do_reset = (argc > 1 && strcmp(argv[1], "--reset") == 0);
    int do_clear = (argc > 1 && strcmp(argv[1], "--clear") == 0);
    CFMutableDictionaryRef match = IOServiceMatching(kIOUSBDeviceClassName);
    SInt32 vid = 0x18d1, pid = 0xd00d;
    CFDictionarySetValue(match, CFSTR(kUSBVendorID), CFNumberCreate(NULL, kCFNumberSInt32Type, &vid));
    CFDictionarySetValue(match, CFSTR(kUSBProductID), CFNumberCreate(NULL, kCFNumberSInt32Type, &pid));
    io_iterator_t it = 0;
    kern_return_t kr = IOServiceGetMatchingServices(kIOMainPortDefault, match, &it);
    if (kr != KERN_SUCCESS) { printf("match err 0x%x\n", kr); return 1; }
    io_service_t dev = IOIteratorNext(it);
    IOObjectRelease(it);
    if (!dev) { printf("0x18d1:0xd00d not found\n"); return 2; }
    IOCFPlugInInterface **plug = NULL;
    SInt32 score = 0;
    kr = IOCreatePlugInInterfaceForService(dev, kIOUSBDeviceUserClientTypeID, kIOCFPlugInInterfaceID, &plug, &score);
    IOObjectRelease(dev);
    if (kr != KERN_SUCCESS || !plug) { printf("plugin err 0x%x\n", kr); return 3; }
    IOUSBDeviceInterface320 **intf = NULL;
    (*plug)->QueryInterface(plug, CFUUIDGetUUIDBytes(kIOUSBDeviceInterfaceID320), (LPVOID *)&intf);
    (*plug)->Release(plug);
    if (!intf) { printf("QueryInterface failed\n"); return 4; }
    kr = (*intf)->USBDeviceOpen(intf);
    printf("USBDeviceOpen: 0x%x\n", kr);
    if (kr == KERN_SUCCESS) {
        UInt8 cfg = 0;
        (*intf)->GetConfiguration(intf, &cfg);
        printf("GetConfiguration: %u\n", cfg);
        if (do_clear) {
            IOUSBFindInterfaceRequest req = { kIOUSBFindInterfaceDontCare, kIOUSBFindInterfaceDontCare, kIOUSBFindInterfaceDontCare, kIOUSBFindInterfaceDontCare };
            io_iterator_t iit = 0;
            (*intf)->CreateInterfaceIterator(intf, &req, &iit);
            io_service_t isvc;
            while ((isvc = IOIteratorNext(iit))) {
                IOCFPlugInInterface **ip = NULL;
                SInt32 sc = 0;
                if (IOCreatePlugInInterfaceForService(isvc, kIOUSBInterfaceUserClientTypeID, kIOCFPlugInInterfaceID, &ip, &sc) == KERN_SUCCESS && ip) {
                    IOUSBInterfaceInterface300 **ii = NULL;
                    (*ip)->QueryInterface(ip, CFUUIDGetUUIDBytes(kIOUSBInterfaceInterfaceID300), (LPVOID *)&ii);
                    (*ip)->Release(ip);
                    if (ii && (*ii)->USBInterfaceOpen(ii) == KERN_SUCCESS) {
                        UInt8 n = 0;
                        (*ii)->GetNumEndpoints(ii, &n);
                        printf("interface endpoints=%u\n", n);
                        for (UInt8 p = 1; p <= n; p++) {
                            UInt8 dir=0, num=0, xfer=0, iv=0; UInt16 maxp=0;
                            (*ii)->GetPipeProperties(ii, p, &dir, &num, &xfer, &maxp, &iv);
                            IOReturn st = (*ii)->GetPipeStatus(ii, p);
                            IOReturn cl = (*ii)->ClearPipeStallBothEnds(ii, p);
                            printf("  pipe %u ep=0x%02x status=0x%x clear=0x%x\n", p, num | (dir ? 0x80 : 0), st, cl);
                        }
                        (*ii)->USBInterfaceClose(ii);
                        (*ii)->Release(ii);
                    }
                }
                IOObjectRelease(isvc);
            }
            IOObjectRelease(iit);
        }
        if (do_reset) {
            kr = (*intf)->USBDeviceReEnumerate(intf, 0);
            printf("USBDeviceReEnumerate: 0x%x\n", kr);
        }
        (*intf)->USBDeviceClose(intf);
    }
    (*intf)->Release(intf);
    return 0;
}
