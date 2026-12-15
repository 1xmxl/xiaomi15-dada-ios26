/* Metadata only. Do not infer capacity from a pointer in the GPT. */
int redwood_ufs_efs_geometry(uint64_t *blocks, uint32_t *bytes);
int
redwood_ufs_efs_geometry(uint64_t *blocks, uint32_t *bytes)
{
	if (!ufs_ready || !ufs_page || !blocks || !bytes || ufs_parts > BLOCK_MAX_PARTS) return ENXIO;
	bool found = false;
	uint64_t count = 0;
	uint32_t width = 0;
	for (uint32_t i=0;i<ufs_parts;i++) {
		volatile struct loader_block_part *p = &ufs_page->part[i];
		if (!(p->flags & BLOCK_PART_UNIT)) continue;
		if (p->lun != 5u && !(p->lun == 0xffu && p->unit == 5u) && ufs_lun[i] != 5u) continue;
		if (found || p->start_lba || (p->lun != 0xffu && p->lun != 5u) ||
		    (ufs_lun[i] != 0xffu && (ufs_lun[i] != 5u || ufs_lun_offset[i]))) return EINVAL;
		count = p->blocks; width = p->block_size; found = true;
	}
	if (!found || !count || !width) return ENOENT;
	*blocks = count; *bytes = width;
	return 0;
}
