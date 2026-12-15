/* Only the backup header can locate its array. UEFI 5.3 permits a gap.
 * All reads are bounded by both the device and the reserved GPT region. */
static int
d96_secondary(uint8_t *scratch, uint64_t backup, uint64_t last,
    uint32_t blocks, uint32_t count, uint32_t crc, const uint8_t *guid,
    uint64_t first, const uint8_t *entries)
{
	if (backup <= blocks || backup - blocks <= last) {
		EFS_LOG("D96c GPT fail=reserved-space\n"); return EINVAL;
	}
	int rc = efs_read_lun5(backup * EFS_SECTOR_BYTES,scratch,EFS_SECTOR_BYTES);
	if (rc) {
		EFS_LOG("D96c GPT fail=backup-io rc=%d\n",rc); return rc;
	}
	uint32_t n = efs_le32(scratch+12);
	if (memcmp(scratch,"EFI PART",8) || efs_le32(scratch+8)!=0x10000u ||
	    n<92 || n>EFS_SECTOR_BYTES || efs_le32(scratch+20)) {
		EFS_LOG("D96c GPT fail=backup-format\n"); return EINVAL;
	}
	if (efs_le32(scratch+16)!=efs_gpt_crc32(scratch,n,true)) {
		EFS_LOG("D96c GPT fail=backup-header-crc\n"); return EINVAL;
	}
	if (efs_le64(scratch+24)!=backup || efs_le64(scratch+32)!=1 ||
	    efs_le64(scratch+40)!=first || efs_le64(scratch+48)!=last) {
		EFS_LOG("D96c GPT fail=backup-geometry\n"); return EINVAL;
	}
	if (memcmp(scratch+56,guid,16)) {
		EFS_LOG("D96c GPT fail=unit-identity\n"); return EINVAL;
	}
	uint64_t table = efs_le64(scratch+72);
	EFS_LOG("D96c GPT table=%llu blocks=%u\n",(unsigned long long)table,blocks);
	if (table <= last || table > backup-blocks || efs_le32(scratch+80)!=count ||
	    efs_le32(scratch+84)!=EFS_GPT_ENTRY_BYTES) {
		EFS_LOG("D96c GPT fail=array-bounds\n"); return EINVAL;
	}
	if (efs_le32(scratch+88)!=crc) {
		EFS_LOG("D96c GPT fail=array-crc-field\n"); return EINVAL;
	}
	for (uint32_t i=0;i<blocks;i++) {
		size_t nbytes = (size_t)count * EFS_GPT_ENTRY_BYTES - i * EFS_SECTOR_BYTES;
		if (nbytes > EFS_SECTOR_BYTES) nbytes = EFS_SECTOR_BYTES;
		rc = efs_read_lun5((table+i)*EFS_SECTOR_BYTES,scratch,EFS_SECTOR_BYTES);
		if (rc) {
			EFS_LOG("D96c GPT fail=array-io block=%u rc=%d\n",i,rc); return rc;
		}
		/* Exact comparison to the CRC-validated primary also checks the backup CRC. */
		if (memcmp(scratch,entries+i*EFS_SECTOR_BYTES,nbytes)) {
			EFS_LOG("D96c GPT fail=array-content block=%u\n",i); return EINVAL;
		}
	}
	return 0;
}
