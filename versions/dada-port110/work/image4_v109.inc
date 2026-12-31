// Adapted from iola1999 K90 xnu/files/iokit/Kernel/GenericARMPE.cpp
/*
 * libimage4 (_darwin_el0_init / img4_chip_select_personalized_ap / img4_chip_instantiate) requires
 * IODeviceTree:/chosen/manifest-properties and OSData properties on /chosen. New loader builds
 * provide these in the device tree; populate any missing entries here so kernels booted under an
 * existing resident loader keep mobileassetd and cryptexd running.
 */
static __attribute__((noinline)) void
publishImage4Properties(void)
{
	IORegistryEntry * chosen = IORegistryEntry::fromPath("/chosen", gIODTPlane);
	if (chosen == NULL) {
		return;
	}
	if (chosen->getProperty("crypto-hash-method") == NULL) {
		static const char kHash[] = "sha2-384";
		OSData * data = OSData::withBytes(kHash, sizeof(kHash));
		if (data != NULL) {
			chosen->setProperty("crypto-hash-method", data);
			data->release();
		}
	}
	static const struct {
		const char * key;
		uint32_t value;
	} kProps[] = {
		{ "chip-epoch", 1 },
		{ "security-domain", 1 },
		{ "mix-n-match-prevention-status", 1 },
	};
	for (size_t i = 0; i < sizeof(kProps) / sizeof(kProps[0]); i++) {
		if (chosen->getProperty(kProps[i].key) == NULL) {
			OSData * data = OSData::withBytes(&kProps[i].value, sizeof(kProps[i].value));
			if (data != NULL) {
				chosen->setProperty(kProps[i].key, data);
				data->release();
			}
		}
	}
	IORegistryEntry * manifest = IORegistryEntry::fromPath("/chosen/manifest-properties", gIODTPlane);
	if (manifest == NULL) {
		manifest = new IORegistryEntry;
		if (manifest != NULL && manifest->init()) {
			static const char kName[] = "manifest-properties";
			manifest->setName("manifest-properties", gIODTPlane);
			manifest->setName("manifest-properties");
			OSData * nameData = OSData::withBytes(kName, sizeof(kName));
			if (nameData != NULL) {
				manifest->setProperty("name", nameData);
				nameData->release();
			}
			if (manifest->getProperty("name") != NULL) {
				manifest->attachToParent(chosen, gIODTPlane);
			}
		}
	}
	OSSafeReleaseNULL(manifest);
	OSSafeReleaseNULL(chosen);
}
