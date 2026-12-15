/* Dada: never use a timeout as proof of service readiness. */
static bool
d96_gate_valid(struct mpss_bb_ready_gate *gate, bool core, bool efs,
    bool ipa_enabled, bool data)
{
	if (!core || !efs || (ipa_enabled && !data)) {
		memset(gate,0,sizeof(*gate));
		return false;
	}
	return true;
}

static bool
mpss_bb_ready_eval(struct mpss_bb_ready_gate *gate, uint64_t now)
{
	if (gate->published) return false;
	if (!gate->stable_seen || now < gate->stable_since_ms) {
		gate->core_seen = gate->stable_seen = true;
		gate->core_first_ms = gate->stable_since_ms = now;
		return false;
	}
	if (now - gate->stable_since_ms < MPSS_BB_READY_STABLE_MS) return false;
	gate->published = true;
	return true;
}
