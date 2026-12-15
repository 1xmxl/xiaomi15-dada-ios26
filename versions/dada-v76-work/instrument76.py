from pathlib import Path
p=Path('analyze76.c')
s=p.read_text()
s=s.replace('#define VK_NO_PROTOTYPES','#define _POSIX_C_SOURCE 200809L\n#include <time.h>\n#define VK_NO_PROTOTYPES').replace(' VkPhysicalDeviceVulkan12Features ft=',r''' GET(GetPhysicalDeviceProperties2);
 VkPhysicalDeviceVulkan12Properties vp={.sType=VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_2_PROPERTIES};
 VkPhysicalDeviceProperties2 pp={.sType=VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PROPERTIES_2,.pNext=&vp};
 GetPhysicalDeviceProperties2(phys,&pp);
 fprintf(stderr,"denorm16=%d rte16=%d preserve16=%d independence=%d/%d\\n",vp.shaderDenormPreserveFloat16,vp.shaderRoundingModeRTEFloat16,vp.shaderSignedZeroInfNanPreserveFloat16,vp.denormBehaviorIndependence,vp.roundingModeIndependence);
 assert(vp.shaderDenormPreserveFloat16 && vp.shaderRoundingModeRTEFloat16 && vp.shaderSignedZeroInfNanPreserveFloat16);
 VkPhysicalDeviceVulkan11Features f11={.sType=VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_1_FEATURES};
 VkPhysicalDeviceVulkan12Features ft=''').replace(' GetPhysicalDeviceFeatures2(phys,&fa);',' ft.pNext=&f11; GetPhysicalDeviceFeatures2(phys,&fa);assert(f11.storageBuffer16BitAccess && ft.shaderFloat16);').replace(' ft.pNext=&exe;', ' f11.pNext=&exe;')
s=s.replace(' VkPipeline pipe; OK(CreateComputePipelines(dev,0,1,&cp,NULL,&pipe));',''' struct timespec t1,t2; VkPipeline pipe;
 if(getenv("TIMING"))cp.flags=0;
 clock_gettime(CLOCK_MONOTONIC,&t1);
 OK(CreateComputePipelines(dev,0,1,&cp,NULL,&pipe));
 clock_gettime(CLOCK_MONOTONIC,&t2);
 if(getenv("TIMING")) {
   printf("%s\\t%lld\\n",argv[file],(long long)(t2.tv_sec-t1.tv_sec)*1000000000LL+(long long)(t2.tv_nsec-t1.tv_nsec));
   DestroyPipeline(dev,pipe,NULL);DestroyShaderModule(dev,mod,NULL);free(spv);continue;
 }''')
Path('measure76.c').write_text(s.replace(r'\\n"',r'\n"'))
