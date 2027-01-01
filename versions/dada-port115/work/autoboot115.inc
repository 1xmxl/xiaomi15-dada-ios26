/* Dual32 disk source is read-only. Do not repurpose the legacy write whitelist. */
static efi_block_io *rom_partition115(void)
{
    static const efi_guid part=EFI_PARTITION_INFO_GUID,blk=EFI_BLOCK_IO_GUID;
    static const efi_guid type=BLOCK_DARWIN_TYPE;
    static const efi_guid du={0x3a4d646b,0xd2ce,0x54c3,{0xac,0xa4,0x55,0x63,0x63,0x2a,0x59,0x42}};
    static const efi_guid vu={0x78489b2c,0xcfd5,0x5bea,{0x80,0x9e,0xad,0x86,0xa0,0xad,0xf1,0xa9}};
    efi_handle *handles;uint64_t count;
    efi_block_io *disk=NULL;
    unsigned seen=0;
    if(EFI_ERROR(BS->locate_handle_buffer(ByProtocol,&part,NULL,&count,&handles)))return NULL;
    for(uint64_t i=0;i<count;i++){
        efi_partition_info *info;efi_block_io *bio;char name[40];
        if(EFI_ERROR(BS->handle_protocol(handles[i],&part,(void **)&info))||info->type!=2)continue;
        ufs_name(info,name,sizeof(name));
        unsigned bit=str_eq(name,"darwin")?1:str_eq(name,"var")?2:0;
        if(!bit)continue;
        if((seen&bit)||EFI_ERROR(BS->handle_protocol(handles[i],&blk,(void **)&bio))||
           !bio->media||!bio->media->logical||bio->media->block_size!=BLOCK115||
           info->start_lba!=(bit==1?55652864ULL:60895744ULL)||
           info->end_lba!=(bit==1?60895743ULL:64041471ULL)||
           bio->media->last_block!=info->end_lba-info->start_lba||
           memcmp(&info->unique_guid,bit==1?&du:&vu,sizeof(du))||
           (bit==1 && memcmp(&info->type_guid,&type,sizeof(type)))){
            seen=0;break;
        }
        seen|=bit;if(bit==1)disk=bio;
    }
    BS->free_pool(handles);
    return seen==3?disk:NULL;
}
static int read_rom115(void){
    efi_block_io *disk=rom_partition115();
    if(!disk){print("D115 Dual32 partition identity mismatch\n");return 0;}
    uint32_t id=disk->media->media_id;
    if(EFI_ERROR(disk->read_blocks(disk,id,FIRST_LBA115,BLOCK115,block_buffer)))return 0;
    unsigned n=disk_size115(block_buffer,disk->media->last_block+1);
    if(!n||n>PAYLOAD_MAX_SIZE)return 0;
    uint32_t crc=word115(block_buffer+12);
    unsigned padded=(n+4095u)&~4095u;
    uint8_t *base=(uint8_t *)(uintptr_t)PAYLOAD_BASE;
    for(unsigned off=0;off<padded;){
        unsigned chunk=padded-off;
        if(chunk>BLOCK_BUFFER_SIZE)chunk=BLOCK_BUFFER_SIZE;
        if(EFI_ERROR(disk->read_blocks(disk,id,FIRST_LBA115+1+off/BLOCK115,chunk,block_buffer)))return 0;
        memcpy(base+off,block_buffer,chunk);off+=chunk;
        if(wdt_armed)wdt_pet();
    }
    return zero115(base+n,padded-n)&&xnup115(base,n,crc);
}
static int rescue115(int ready){
    if(!ready)return 0;
    uint64_t freq=READ_SYSREG(CNTFRQ_EL0);
    if(!freq)freq=19200000;
    uint64_t start=READ_SYSREG(CNTPCT_EL0);
    for(unsigned i=0;i<600 && READ_SYSREG(CNTPCT_EL0)-start<3*freq;i++){
        uint32_t msg=UsbDeviceEventNoEvent;
        usb_device_event_data ev;
        uint64_t sz=0;
        USB->handle_event(&msg,&sz,&ev);
        if(msg==UsbDeviceEventDeviceStateChange){
            usb_connected=(ev.device_state==UsbDeviceStateConnected);
            usb_rx_queued=0;
        }
        if(usb_connected)return 1;
        if(wdt_armed)wdt_pet();
        BS->stall(5000);
    }
    return 0;
}
static void autoboot115(void){
    int ready=usb_start();
    if(ready)flush_log();
    if(rescue115(ready)){usb_command_loop();return;}
    if(!read_rom115()){
        memset((void *)(uintptr_t)PAYLOAD_BASE,0,8);
        print("D115 DADABOOT refused, rescue only\n");
        if(ready)usb_command_loop();
        return;
    }
    if(USB && usb_started115){
        if(!USB->stop || EFI_ERROR(USB->stop())){
            print("D115 USB stop failed\n");if(ready)usb_command_loop();return;
        }
    }
    USB=NULL;usb_connected=usb_rx_queued=0;
    print("D115 DADABOOT verified, native handoff\n");
    if(wdt_armed)wdt_pet();
    if(!run_kernel(0,0) && usb_start())usb_command_loop();
}
