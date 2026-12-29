package dev.didit;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.Editable;
import android.text.InputType;
import android.text.TextWatcher;
import android.view.View;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import java.io.File;
import java.io.FileOutputStream;
import java.io.OutputStreamWriter;
import java.io.Writer;
import java.nio.charset.StandardCharsets;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Records what really arrives: the text in the field and every tap, in files/state.json.
 * There are no anonymous classes here, because d8 crashed on them with JDK 21.
 */
public class Main extends Activity implements TextWatcher {
  private static final int FULL = FrameLayout.LayoutParams.MATCH_PARENT;

  private final Handler handler = new Handler(Looper.getMainLooper());
  private JSONArray taps = new JSONArray();
  private String run = "";
  private boolean moved;
  private boolean saveDue;
  private FrameLayout page;
  private EditText field;
  private Button moving;

  @Override public void onCreate(Bundle saved) {
    super.onCreate(saved);
    getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
    build(getIntent());
  }

  @Override public void onNewIntent(Intent intent) {
    super.onNewIntent(intent);
    if ("move".equals(intent.getStringExtra("do"))) move();
    else build(intent);
  }

  private void build(Intent intent) {
    String id = intent.getStringExtra("run");
    run = id == null ? "" : id;
    taps = new JSONArray();
    moved = false;

    page = new FrameLayout(this);
    page.setOnClickListener(v -> tapped("Background"));
    setContentView(page);

    // A tool may tap the field to focus it, so taps on it are not recorded.
    field = new EditText(this);
    field.setHint("Message");
    field.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE
        | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
    field.setMaxLines(3);
    field.addTextChangedListener(this);
    place(field, 16, 48, 328, 104);

    button("Normal", 16, 184);
    button("Covered", 16, 312);
    moving = button("Moving", 16, 464);

    // An opaque panel over "Covered", as when a sheet opens over a page.
    View panel = new View(this);
    panel.setBackgroundColor(Color.rgb(255, 224, 178));
    panel.setElevation(dp(16));
    panel.setOnClickListener(v -> tapped("Panel"));
    place(panel, 0, 280, FULL, 144);

    field.requestFocus();
    save();
  }

  /** Moves a button down and puts another one in its old place. */
  private void move() {
    if (moved) return;
    moved = true;
    FrameLayout.LayoutParams p = (FrameLayout.LayoutParams) moving.getLayoutParams();
    p.topMargin += dp(72);
    moving.setLayoutParams(p);
    button("Intruder", 16, 464);
    save();
  }

  private Button button(String name, int left, int top) {
    Button b = new Button(this);
    b.setText(name);
    b.setAllCaps(false);
    b.setOnClickListener(v -> tapped(name));
    place(b, left, top, 160, 56);
    return b;
  }

  private void place(View v, int left, int top, int width, int height) {
    FrameLayout.LayoutParams p =
        new FrameLayout.LayoutParams(width == FULL ? FULL : dp(width), dp(height));
    p.leftMargin = dp(left);
    p.topMargin = dp(top);
    page.addView(v, p);
  }

  private int dp(int n) {
    return Math.round(n * getResources().getDisplayMetrics().density);
  }

  private void tapped(String name) {
    taps.put(name);
    save();
  }

  @Override public void beforeTextChanged(CharSequence s, int start, int count, int after) {}
  @Override public void onTextChanged(CharSequence s, int start, int before, int count) {}
  @Override public void afterTextChanged(Editable e) { save(); }

  private void save() {
    if (saveDue) return;
    saveDue = true;
    handler.postDelayed(this::write, 50);
  }

  private void write() {
    saveDue = false;
    File tmp = new File(getFilesDir(), "state.tmp");
    try (Writer w = new OutputStreamWriter(new FileOutputStream(tmp), StandardCharsets.UTF_8)) {
      w.write(new JSONObject().put("run", run).put("moved", moved)
          .put("text", field.getText().toString()).put("taps", taps).toString());
    } catch (Exception e) {
      throw new RuntimeException(e);
    }
    if (!tmp.renameTo(new File(getFilesDir(), "state.json"))) {
      throw new RuntimeException("could not save the record");
    }
  }
}
