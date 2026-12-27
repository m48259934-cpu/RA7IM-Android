package com.ra7im.explainer;

import android.os.Bundle;

interface IIsolatedExecutionService {
    Bundle probe(int loopbackPort);
    byte[] boundedEcho(in byte[] payload);
}