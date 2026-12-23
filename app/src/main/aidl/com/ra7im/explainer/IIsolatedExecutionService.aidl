package com.ra7im.explainer;

import android.os.Bundle;

interface IIsolatedExecutionService {
    Bundle probe();
    byte[] boundedEcho(in byte[] payload);
}