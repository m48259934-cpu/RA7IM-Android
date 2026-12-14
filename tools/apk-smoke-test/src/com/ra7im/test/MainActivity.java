package com.ra7im.test;

import android.app.Activity;
import android.os.Bundle;
import android.widget.TextView;

public class MainActivity extends Activity {
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        TextView text = new TextView(this);
        text.setText("RA7IM Test - APK Works!");
        text.setTextSize(24);
        text.setGravity(17);

        setContentView(text);
    }
}
