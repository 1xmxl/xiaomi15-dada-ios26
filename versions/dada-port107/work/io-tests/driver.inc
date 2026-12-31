enum dada_fw_storage { FW_HEAP, FW_RESERVED, FW_KMEM };

static void
fw_file_put(uint8_t *data, uint32_t size, enum dada_fw_storage storage)
{
	if (data == NULL) return;
	if (storage == FW_KMEM) {
		kmem_free(kernel_map, (vm_offset_t)data, round_page(size));
	} else if (storage == FW_HEAP) {
		kfree_data(data, size);
	}
}

static uint8_t *
fw_file(const char *name, uint32_t *size, enum dada_fw_storage *storage)
{
	char path[96];
	vfs_context_t context = vfs_context_kernel();
	vnode_t vnode = NULLVP;
	struct vnode_attr attributes;
	uint8_t *data;
	int left = 0, error = ENOENT;
	const uint8_t *in_image;
	uint64_t image_size = 0;

	/* First from the small image as it lies in memory (redwood_image.c), as the GPU's and the audio DSP's firmware
	 * is: no root and no path needed. Through the file system, a boot without iOS answered ENOENT for every file of
	 * /redwood/fw that init itself could list (runs wifi5/wifi6, 28 October). */
	*size = 0;
	if (storage != NULL) *storage = FW_HEAP;
	in_image = redwood_image_file("fw", name, &image_size, NULL);
	if (in_image != NULL && image_size != 0 && image_size <= (32u << 20)) {
		data = kalloc_data((vm_size_t)image_size, Z_WAITOK);
		if (data != NULL) {
			memcpy(data, in_image, (size_t)image_size);
			*size = (uint32_t)image_size;
			return data;
		}
	}

	snprintf(path, sizeof(path), "/redwood/fw/%s", name);
	if (rootvnode == NULLVP || (error = vnode_lookup(path, 0, &vnode, context)) != 0) {
		int first = error;

		snprintf(path, sizeof(path), "/fw/%s", name);
		if (rootvnode == NULLVP || (error = vnode_lookup(path, 0, &vnode, context)) != 0) {
			say("fw: %s: lookup %d, under /fw %d (root %s)\n", name, first, error, rootvnode ? "set" : "NONE");
			return NULL;
		}
	}
	VATTR_INIT(&attributes);
	VATTR_WANTED(&attributes, va_data_size);
	if ((error = vnode_getattr(vnode, &attributes, context)) != 0 || attributes.va_data_size == 0 ||
	    attributes.va_data_size > (32u << 20)) {
		say("fw: %s: getattr %d, size %llu\n", path, error, (unsigned long long)attributes.va_data_size);
		vnode_put(vnode);
		return NULL;
	}
	enum dada_fw_storage kind = FW_HEAP;
	if (wifi_fw_scratch != NULL && attributes.va_data_size > (1u << 20) && attributes.va_data_size <= (8u << 20)) {
		data = wifi_fw_scratch;
		kind = FW_RESERVED;
		say("fw: %s: using pre-reserved 8 MiB scratch for %llu bytes\n", path, (unsigned long long)attributes.va_data_size);
	} else {
		data = kalloc_data(attributes.va_data_size, Z_WAITOK);
		if (data == NULL) {
			vm_offset_t kva = 0;
			if (kmem_alloc(kernel_map, &kva, round_page(attributes.va_data_size),
			    KMA_ZERO, VM_KERN_MEMORY_IOKIT) == KERN_SUCCESS) {
				data = (uint8_t *)kva;
				kind = FW_KMEM;
				say("fw: %s: kmem_alloc fallback ok for %llu bytes\n", path, (unsigned long long)attributes.va_data_size);
			}
		}
	}
	if (data == NULL) {
		say("fw: %s: no memory for %llu bytes\n", path, (unsigned long long)attributes.va_data_size);
	} else {
		/* in pieces of 1 MB: one read of a whole 7 MB amss20.bin came back short, and a short read used to look
		 * exactly like a missing file */
		for (uint64_t at = 0; at < attributes.va_data_size;) {
			uint64_t piece = MIN(attributes.va_data_size - at, 1u << 20);

			left = 0;
			error = vn_rdwr(UIO_READ, vnode, (caddr_t)data + at, (int)piece, (off_t)at, UIO_SYSSPACE, 0,
			    vfs_context_ucred(context), &left, vfs_context_proc(context));
			if (error != 0 || left < 0 || (uint64_t)left >= piece) {
				say("fw: %s: read at %llu: error %d, %d of %llu left\n", path, (unsigned long long)at, error, left,
				    (unsigned long long)piece);
				fw_file_put(data, (uint32_t)attributes.va_data_size, kind);
				data = NULL;
				break;
			}
			at += piece - (uint64_t)left;
		}
	}
	vnode_put(vnode);
	if (data == NULL) return NULL;
	if (storage != NULL) *storage = kind;
	*size = (uint32_t)attributes.va_data_size;
	return data;
}


static int
touch_write(__unused dev_t dev, struct uio *uio, __unused int ioflag)
{
	struct redwood_touch t = { 0 };
	int error = 0;
	if (uio_resid(uio) % (user_ssize_t)sizeof(t) != 0) return EINVAL;

	while (uio_resid(uio) >= (user_ssize_t)sizeof(t)) {
		error = uiomove((caddr_t)&t, sizeof(t), uio);
		if (error) {
			break;
		}
		if (t.type < REDWOOD_TOUCH_DOWN || t.type > REDWOOD_BUTTON_UP) {
			return EINVAL;
		}
		touch_post(t.type, t.finger, t.x, t.y, false, false, touch_boost_injected != 0);
	}
	return error;
}

