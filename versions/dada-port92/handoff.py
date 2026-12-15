edit(2771,2774,donor(5789,5796))
# RAM mode receives the same payload. Complete the synchronous reply before relinquishing UEFI USB.
after(4915,'''#if DADA_RAM_RUN
			int ram_run = 0;
			struct payload_info staged;
			if (!have_cp && !usb_rx_queued && USB != NULL && USB->stop != NULL &&
			    parse_payload(&staged, 0) && staged.kernel != NULL && staged.cmdline != NULL) {
				for (const char *c = staged.cmdline; *c; ++c) {
					if ((c == staged.cmdline || c[-1] == ' ') && starts_with(c, "core0_idle=2") &&
					    (c[12] == ' ' || c[12] == 0)) {
						if (!EFI_ERROR(USB->stop())) {
							USB = NULL;
							usb_connected = 0;
							ram_run = 1;
							print("dada92: RAM handoff, firmware USB stopped\\n");
						} else {
							print("dada92: USB stop refused, keeping monitor\\n");
						}
						break;
					}
				}
			}
#endif
''')
after(4919,'''#if DADA_RAM_RUN
			if (ram_run) {
				reboot();
				for (;;) { __asm__ volatile ("wfe"); }
			}
#endif
''')


