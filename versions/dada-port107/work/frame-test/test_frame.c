/* Linux regression test. Use the extracted profiles, mock only the device I/O. */
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <sys/ioctl.h>
#include <unistd.h>
#include <string.h>
#include <stdio.h>
#include <stdlib.h>
#include "annibale_camera.h"
static struct annibale_camera_profile installed;
static struct annibale_camera_frame frame;
static struct annibale_camera_capture status;
static int mock_open(const char *name, int flags) {
    if (!strcmp(name, ANNIBALE_CAMERA_DEVICE)) return 1000;
    return open(strstr(name, "sunny") ? "1.tab" : "2.tab", flags);
}
static ssize_t put(int fd, const void *buf, size_t len) {
    const struct annibale_camera_command *c = buf;
    assert(fd == 1000 && c->command == ANNIBALE_CAMERA_PROFILE && len == sizeof(*c)+c->bytes);
    memcpy(&installed, c+1, sizeof installed);
    assert(installed.bayer == 1);
    return len;
}
static int ctrl(int fd, unsigned long op, void *arg) {
    assert(fd == 1000);
    if (op == CAMIOC_G_INFO)
        ((struct annibale_camera_info*)arg)->flags = ANNIBALE_CAM_INFO_FLAG_NATIVE_PROFILE |
            ANNIBALE_CAM_INFO_FLAG_BACK_MODE24 | ANNIBALE_CAM_INFO_FLAG_FRONT_MODE4;
    else { assert(op == CAMIOC_CAPTURE); memcpy(arg, &status, sizeof status); }
    return 0;
}
static ssize_t take(int fd, void *buf, size_t len) {
    if (fd != 1000) return read(fd,buf,len);
    memcpy(buf,&frame,sizeof frame);
    return len;
}
#define open mock_open
#define read take
#define write put
#define ioctl ctrl
#ifdef BEFORE
#include "old.inc"
#else
#include "camera_device_native.inc"
#endif
int main(void) {
    for (unsigned i=1; i<=2; i++) {
        struct annibale_camera_profile p;
        int fd=camera_native_open(i,&p);
        assert(fd==1000 && installed.sensor==i && installed.mode==(i==1?24:5));
        frame=(struct annibale_camera_frame){.magic=ANNIBALE_CAMERA_MAGIC,.header_bytes=sizeof frame,
          .width=p.width,.height=p.height,.stride=p.stride,.format=1,.sensor=i,.bayer=i==1?0:3,.sequence=1,.time=12};
        status=(struct annibale_camera_capture){.state=6,.flags=3,.width=p.width,.height=p.height,
          .stride=p.stride,.bytes=p.stride*p.height,.sequence=1,.time=12};
        struct annibale_camera_capture got;
        size_t n=sizeof frame+status.bytes;
        void *buf=calloc(1,n);
        assert(buf);
        ssize_t rc=camera_native_frame(fd,&p,buf,n,&got);
        printf("sensor=%u table=%u profile=%u frame=%u bytes=%zd errno=%d\n",
            i,installed.bayer,p.bayer,frame.bayer,rc,rc<0?errno:0);
#ifdef BEFORE
        assert(rc==-1 && errno==EIO);
#else
        assert(rc==(ssize_t)n);
        frame.bayer=1; assert(camera_native_frame(fd,&p,buf,n,&got)==-1 && errno==EIO);
        frame.bayer=p.bayer; frame.sequence++; assert(camera_native_frame(fd,&p,buf,n,&got)==-1 && errno==EIO);
        frame.sequence--; assert(camera_native_frame(fd,&p,buf,n-1,&got)==-1 && errno==EIO);
        status.flags=1; assert(camera_native_frame(fd,&p,buf,n,&got)==-1 && errno==EIO);
#endif
        free(buf);
    }
}
