// Offline pipeline compiler. No buffers are submitted and no GPU time is inferred.
#define _POSIX_C_SOURCE 200809L
#include <time.h>
#define VK_NO_PROTOTYPES
#include <vulkan/vulkan.h>
#include <stdlib.h>
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include <dlfcn.h>
#include <assert.h>
#define OK(v) do { VkResult e=(v); if(e!=VK_SUCCESS){fprintf(stderr,"line %d, VkResult %d\n",__LINE__,e);exit(2);} } while(0)
#define GET(n) PFN_vk##n n = (PFN_vk##n)fn(instance,"vk"#n);assert(n)
#define DEV(n) PFN_vk##n n = (PFN_vk##n)GetDeviceProcAddr(dev,"vk"#n);assert(n)
static void save(const char *f,const char *tag,const void *p,size_t size) {
 char name[1024]; snprintf(name,sizeof(name),"%s.%s",f,tag);
 FILE *o=fopen(name,"wb");assert(o);fwrite(p,1,size,o);fclose(o);
}
int main(int argc,char**argv){
 void*h=dlopen("build/src/freedreno/vulkan/libvulkan_freedreno.so",RTLD_NOW|RTLD_LOCAL);
 if(!h){puts(dlerror());return 1;}
 PFN_vkGetInstanceProcAddr fn=(PFN_vkGetInstanceProcAddr)dlsym(h,"vk_icdGetInstanceProcAddr"); assert(fn);
 VkInstance instance=VK_NULL_HANDLE;
 GET(CreateInstance);
 VkApplicationInfo app={.sType=VK_STRUCTURE_TYPE_APPLICATION_INFO,.apiVersion=VK_API_VERSION_1_3,.pApplicationName="offline76"};
 VkInstanceCreateInfo ic={.sType=VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO,.pApplicationInfo=&app};
 OK(CreateInstance(&ic,NULL,&instance));GET(EnumeratePhysicalDevices);GET(GetPhysicalDeviceProperties);GET(GetPhysicalDeviceFeatures2);
 GET(CreateDevice);GET(GetDeviceProcAddr); GET(DestroyInstance);
 uint32_t num=1; VkPhysicalDevice phys; OK(EnumeratePhysicalDevices(instance,&num,&phys));assert(num==1);
 VkPhysicalDeviceProperties props;GetPhysicalDeviceProperties(phys,&props);fprintf(stderr,"%s\n",props.deviceName);assert(strstr(props.deviceName,"830"));
 GET(GetPhysicalDeviceProperties2);
 VkPhysicalDeviceVulkan12Properties vp={.sType=VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_2_PROPERTIES};
 VkPhysicalDeviceProperties2 pp={.sType=VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PROPERTIES_2,.pNext=&vp};
 GetPhysicalDeviceProperties2(phys,&pp);
 fprintf(stderr,"denorm16=%d rte16=%d preserve16=%d independence=%d/%d\n",vp.shaderDenormPreserveFloat16,vp.shaderRoundingModeRTEFloat16,vp.shaderSignedZeroInfNanPreserveFloat16,vp.denormBehaviorIndependence,vp.roundingModeIndependence);
 assert(vp.shaderDenormPreserveFloat16 && vp.shaderRoundingModeRTEFloat16 && vp.shaderSignedZeroInfNanPreserveFloat16);
 VkPhysicalDeviceVulkan11Features f11={.sType=VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_1_FEATURES};
 VkPhysicalDeviceVulkan12Features ft={.sType=VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_2_FEATURES};
 VkPhysicalDeviceFeatures2 fa={.sType=VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_FEATURES_2,.pNext=&ft};
 ft.pNext=&f11; GetPhysicalDeviceFeatures2(phys,&fa);assert(f11.storageBuffer16BitAccess && ft.shaderFloat16);fprintf(stderr,"f16=%d int64=%d bda=%d\n",ft.shaderFloat16,fa.features.shaderInt64,ft.bufferDeviceAddress);
 assert(fa.features.shaderStorageImageReadWithoutFormat);fprintf(stderr,"shaderStorageImageReadWithoutFormat verified on offline device\n");
 VkPhysicalDevicePipelineExecutablePropertiesFeaturesKHR exe={.sType=VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PIPELINE_EXECUTABLE_PROPERTIES_FEATURES_KHR,.pipelineExecutableInfo=1};
 f11.pNext=&exe;
 float prio=1.f;
 VkDeviceQueueCreateInfo q={.sType=VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO,.queueCount=1,.pQueuePriorities=&prio};
 const char *ext="VK_KHR_pipeline_executable_properties";
 VkDeviceCreateInfo dc={.sType=VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO,.pNext=&fa,.queueCreateInfoCount=1,.pQueueCreateInfos=&q,.enabledExtensionCount=1,.ppEnabledExtensionNames=&ext};
 VkDevice dev;OK(CreateDevice(phys,&dc,NULL,&dev));
 DEV(CreateDescriptorSetLayout);DEV(CreatePipelineLayout);DEV(CreateShaderModule);DEV(CreateComputePipelines);
 DEV(GetPipelineExecutableStatisticsKHR);DEV(GetPipelineExecutableInternalRepresentationsKHR);DEV(DestroyPipeline);DEV(DestroyShaderModule);DEV(DestroyPipelineLayout);DEV(DestroyDescriptorSetLayout);DEV(DestroyDevice);
 VkDescriptorSetLayout layouts[2];
 VkDescriptorSetLayoutCreateInfo lc={.sType=VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO};
 OK(CreateDescriptorSetLayout(dev,&lc,NULL,&layouts[0]));
 VkDescriptorType types[]={VK_DESCRIPTOR_TYPE_SAMPLED_IMAGE,VK_DESCRIPTOR_TYPE_STORAGE_IMAGE,VK_DESCRIPTOR_TYPE_SAMPLER,VK_DESCRIPTOR_TYPE_SAMPLER,VK_DESCRIPTOR_TYPE_SAMPLER,VK_DESCRIPTOR_TYPE_UNIFORM_TEXEL_BUFFER,VK_DESCRIPTOR_TYPE_STORAGE_TEXEL_BUFFER};
 VkDescriptorSetLayoutBinding bindings[7]={0};
 for(unsigned i=0;i<7;i++)bindings[i]=(VkDescriptorSetLayoutBinding){i,types[i],128,VK_SHADER_STAGE_COMPUTE_BIT,0};
 lc.bindingCount=7;lc.pBindings=bindings;OK(CreateDescriptorSetLayout(dev,&lc,NULL,&layouts[1]));
 VkPushConstantRange range={VK_SHADER_STAGE_COMPUTE_BIT,0,128};
 VkPipelineLayoutCreateInfo plc={.sType=VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO,.setLayoutCount=2,.pSetLayouts=layouts,.pushConstantRangeCount=1,.pPushConstantRanges=&range};
 VkPipelineLayout layout; OK(CreatePipelineLayout(dev,&plc,NULL,&layout));
 for(int file=1;file<argc;file++){
 FILE *in=fopen(argv[file],"rb");assert(in);fseek(in,0,SEEK_END);size_t sz=ftell(in);rewind(in);
 uint32_t *spv=malloc(sz);assert(fread(spv,1,sz,in)==sz);fclose(in);
 VkShaderModuleCreateInfo sm={.sType=VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO,.codeSize=sz,.pCode=spv};
 VkShaderModule mod;OK(CreateShaderModule(dev,&sm,NULL,&mod));
 uint32_t words[8]={8,8,1,0,0,8,8,1};
 if(getenv("TGX"))words[0]=words[5]=atoi(getenv("TGX"));
 if(getenv("TGY"))words[1]=words[6]=atoi(getenv("TGY"));
 VkSpecializationMapEntry entries[8];for(unsigned i=0;i<8;i++)entries[i]=(VkSpecializationMapEntry){i,i*4,4};
 VkSpecializationInfo si={8,entries,32,words};
 VkComputePipelineCreateInfo cp={.sType=VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO,.flags=VK_PIPELINE_CREATE_CAPTURE_STATISTICS_BIT_KHR|VK_PIPELINE_CREATE_CAPTURE_INTERNAL_REPRESENTATIONS_BIT_KHR,.stage={.sType=VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,.stage=VK_SHADER_STAGE_COMPUTE_BIT,.module=mod,.pName="main",.pSpecializationInfo=&si},.layout=layout};
 struct timespec t1,t2; VkPipeline pipe;
 if(getenv("TIMING"))cp.flags=0;
 clock_gettime(CLOCK_MONOTONIC,&t1);
 OK(CreateComputePipelines(dev,0,1,&cp,NULL,&pipe));
 clock_gettime(CLOCK_MONOTONIC,&t2);
 if(getenv("TIMING")) {
   printf("%s\t%lld\n",argv[file],(long long)(t2.tv_sec-t1.tv_sec)*1000000000LL+(long long)(t2.tv_nsec-t1.tv_nsec));
   DestroyPipeline(dev,pipe,NULL);DestroyShaderModule(dev,mod,NULL);free(spv);continue;
 }
 VkPipelineExecutableInfoKHR pi={.sType=VK_STRUCTURE_TYPE_PIPELINE_EXECUTABLE_INFO_KHR,.pipeline=pipe};
 uint32_t cnt=0;OK(GetPipelineExecutableStatisticsKHR(dev,&pi,&cnt,NULL));assert(cnt&&cnt<=128);
 VkPipelineExecutableStatisticKHR st[128]={0};for(int i=0;i<cnt;i++)st[i].sType=VK_STRUCTURE_TYPE_PIPELINE_EXECUTABLE_STATISTIC_KHR;
 OK(GetPipelineExecutableStatisticsKHR(dev,&pi,&cnt,st));
 printf("%s",argv[file]);for(unsigned i=0;i<cnt;i++)printf("\t%s=%llu",st[i].name,(unsigned long long)st[i].value.u64);puts("");fflush(stdout);
 uint32_t ircnt=0; OK(GetPipelineExecutableInternalRepresentationsKHR(dev,&pi,&ircnt,NULL));assert(ircnt<=10);
 VkPipelineExecutableInternalRepresentationKHR ir[10]={0};for(int i=0;i<ircnt;i++)ir[i].sType=VK_STRUCTURE_TYPE_PIPELINE_EXECUTABLE_INTERNAL_REPRESENTATION_KHR;
 OK(GetPipelineExecutableInternalRepresentationsKHR(dev,&pi,&ircnt,ir));
 for(int i=0;i<ircnt;i++)ir[i].pData=calloc(1,ir[i].dataSize+1);
 OK(GetPipelineExecutableInternalRepresentationsKHR(dev,&pi,&ircnt,ir));
 for(int i=0;i<ircnt;i++){save(argv[file],strstr(ir[i].name,"Assembly")?"asm":strstr(ir[i].name,"Final")?"nir":"initial",ir[i].pData,strlen(ir[i].pData));free(ir[i].pData);}
 DestroyPipeline(dev,pipe,NULL);DestroyShaderModule(dev,mod,NULL);free(spv);
 }
 DestroyPipelineLayout(dev,layout,NULL);for(int i=0;i<2;i++)DestroyDescriptorSetLayout(dev,layouts[i],NULL);
 DestroyDevice(dev,NULL);DestroyInstance(instance,NULL);return 0;
}
