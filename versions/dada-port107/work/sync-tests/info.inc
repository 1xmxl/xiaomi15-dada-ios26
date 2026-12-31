	case kFBMethodSupportedFrameInfo: {
		bool supported = gDadaFrameInfo && gFBClientsLock && fOwner && fOwner->fScan && fOwner->fRetireStarted;
		if (args->scalarOutputCount) {
			args->scalarOutputCount = supported && args->scalarOutputCount >= 2 ? 2 : 1;
			out[0] = supported ? 1 : 0;
			if (args->scalarOutputCount == 2) out[1] = 0;
		}
		if (args->structureOutput && args->structureOutputSize) {
			bzero(args->structureOutput, args->structureOutputSize);
			if (supported) strlcpy((char *)args->structureOutput, "Presentation_time", args->structureOutputSize);
		}
		return kIOReturnSuccess;
	}
