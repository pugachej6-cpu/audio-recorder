package com.example.recorder

import android.app.Activity
import android.content.Intent
import android.media.projection.MediaProjectionManager
import android.text.Editable
import android.text.InputType
import android.text.TextWatcher
import android.util.DisplayMetrics
import android.view.View
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import org.json.JSONObject
import java.util.Locale

/** Вкладка «Запись»: звук, экран, область, все форматы и разрешения. */
class RecordPage(private val host: Host) {
    private val ui = host.ui
    val view = ui.vbox()

    private val modeGroup = ui.toggle(
        listOf(Triple("audio", "♫  Только звук", "blue"), Triple("av", "Экран + звук", "purple"),
            Triple("video", "Только экран", "red")), onChange = { applyMode() })
    private val panel = SettingsPanel(ui, showRate = false, showFps = true, showSpeed = true, prefs = host.activity.getSharedPreferences("p", android.content.Context.MODE_PRIVATE), key = "record")
    private val regionBox = ui.vbox()
    private val regionGroup = ui.toggle(
        listOf(Triple("full", "Весь экран", "blue"), Triple("area", "Своя область", "orange")), onChange = { })
    private val readout = ui.text("", 13f)
    private val fields = ArrayList<EditText>()
    private var suppress = false
    private val screenDm = DisplayMetrics()
    private val picker: RegionPicker
    private val btn = ui.button("● Начать запись", "green", sizeSp = 20f, heightDp = 62)
    private val status = ui.text("", 14f)
    private val editBtn = ui.button("✂ Открыть последнюю запись в редакторе", "orange")
    private var lastService: Class<*> = RecorderService::class.java

    init {
        @Suppress("DEPRECATION")
        host.activity.windowManager.defaultDisplay.getRealMetrics(screenDm)
        picker = RegionPicker(host.activity) { c -> showCrop(c) }
        picker.aspect = screenDm.widthPixels.toFloat() / screenDm.heightPixels.toFloat()

        view.addView(ui.section("Что записывать")); view.addView(modeGroup)
        view.addView(FolderBar(host).view)
        view.addView(panel.view)

        // --- область кадра
        regionBox.addView(ui.section("Область экрана"))
        regionBox.addView(regionGroup)
        regionBox.addView(picker, LinearLayout.LayoutParams(MATCH, ui.dp(250)))
        val row = LinearLayout(host.activity).apply { orientation = LinearLayout.HORIZONTAL }
        for (name in listOf("X %", "Y %", "Ширина %", "Высота %")) {
            val col = ui.vbox().apply { addView(ui.text(name, 12f)) }
            val et = EditText(host.activity).apply {
                inputType = InputType.TYPE_CLASS_NUMBER or InputType.TYPE_NUMBER_FLAG_DECIMAL
                textSize = 14f; setText("0")
                addTextChangedListener(object : TextWatcher {
                    override fun afterTextChanged(s: Editable?) { if (!suppress) fromFields() }
                    override fun beforeTextChanged(s: CharSequence?, a: Int, b: Int, c: Int) {}
                    override fun onTextChanged(s: CharSequence?, a: Int, b: Int, c: Int) {}
                })
            }
            fields += et; col.addView(et)
            row.addView(col, ui.lp(0, WRAP, weight = 1f, left = 2, right = 2))
        }
        regionBox.addView(row)
        regionBox.addView(readout)
        regionBox.addView(ui.text("Окно одного приложения: в системном окне разрешения Android выберите «Одно приложение» (Android 14 и новее).", 12f))
        view.addView(regionBox)
        showCrop(picker.crop)

        view.addView(btn, ui.lp(MATCH, WRAP, top = 18))
        view.addView(status, ui.lp(MATCH, WRAP, top = 8))
        view.addView(editBtn, ui.lp(MATCH, WRAP, top = 8))
        editBtn.visibility = View.GONE
        editBtn.setOnClickListener { RecState.lastUri?.let { host.openInEditor(it) } }
        btn.setOnClickListener { onStartStop() }
        applyMode()
    }

    private fun applyMode() {
        val m = modeGroup.value
        panel.showAudio(m != "video")
        panel.showVideo(m != "audio")
        regionBox.visibility = if (m == "audio") View.GONE else View.VISIBLE
    }

    fun onEncodersReady() = panel.refreshAvailability()

    private fun showCrop(c: Crop) {
        suppress = true
        val v = listOf(c.x, c.y, c.w, c.h)
        for (i in 0..3) fields[i].setText(String.format(Locale.US, "%.0f", v[i] * 100))
        suppress = false
        val pw = (screenDm.widthPixels * c.w).toInt(); val ph = (screenDm.heightPixels * c.h).toInt()
        readout.text = "Размер области: $pw × $ph пикселей"
        regionGroup.select(if (c.x < 0.005 && c.y < 0.005 && c.w > 0.995 && c.h > 0.995) "full" else "area")
    }

    private fun fromFields() {
        val p = fields.map { (it.text.toString().toDoubleOrNull() ?: 0.0) / 100.0 }
        val x = p[0].coerceIn(0.0, 0.9); val y = p[1].coerceIn(0.0, 0.9)
        val w = p[2].coerceIn(0.1, 1.0 - x); val h = p[3].coerceIn(0.1, 1.0 - y)
        picker.crop = Crop(x, y, w, h)
        readout.text = "Размер области: ${(screenDm.widthPixels * w).toInt()} × ${(screenDm.heightPixels * h).toInt()} пикселей"
        regionGroup.select("area")
    }

    private fun onStartStop() {
        when (RecState.phase) {
            "recording" -> host.activity.startService(Intent(host.activity, lastService).setAction("stop"))
            "processing" -> {}
            else -> {
                if (host.treeUri() == null) { host.toast("Сначала выберите папку для записей"); return }
                host.ensurePermissions {
                    val mpm = host.activity.getSystemService(MediaProjectionManager::class.java)
                    host.startForResult(mpm.createScreenCaptureIntent()) { res, data ->
                        if (res == Activity.RESULT_OK && data != null) begin(res, data)
                    }
                }
            }
        }
    }

    private fun begin(res: Int, data: Intent) {
        val mode = modeGroup.value
        val cfg = panel.get()
        lastService = if (mode == "audio") RecorderService::class.java else ScreenRecorderService::class.java
        val crop = if (mode != "audio" && regionGroup.value == "area") picker.crop else null
        val i = Intent(host.activity, lastService).apply {
            putExtra("code", res); putExtra("data", data)
            putExtra("tree", host.treeUri().toString()); putExtra("mode", mode); putExtra("cfg", cfg.toJson())
            putExtra("crop", if (crop == null) "" else JSONObject().put("x", crop.x).put("y", crop.y).put("w", crop.w).put("h", crop.h).toString())
            putExtra("sw", screenDm.widthPixels); putExtra("sh", screenDm.heightPixels); putExtra("dpi", screenDm.densityDpi)
        }
        RecState.phase = "recording"; RecState.message = ""
        RecState.service = if (mode == "audio") "audio" else "screen"
        AppLog.i("Начата запись: режим $mode, формат ${cfg.fmt}")
        host.activity.startForegroundService(i)
    }

    /** Вызывается главным экраном раз в секунду. */
    fun refresh() {
        when (RecState.phase) {
            "recording" -> { btn.text = "■ Остановить и сохранить"; ui.skin(btn, "red"); btn.isEnabled = true
                status.text = "Идёт запись. Включите музыку или видео в любом приложении." }
            "processing" -> { btn.text = "Сохранение…"; ui.skin(btn, "off"); btn.isEnabled = false
                status.text = RecState.message.ifBlank { "Обработка файла…" } }
            else -> { btn.text = "● Начать запись"; ui.skin(btn, "green"); btn.isEnabled = true
                status.text = RecState.message }
        }
        editBtn.visibility = if (RecState.lastUri != null && RecState.phase == "idle") View.VISIBLE else View.GONE
    }
}

/** Строка «Папка для записей» с кнопкой выбора; обновляется, когда папку меняют на другой вкладке. */
class FolderBar(host: Host) {
    val view = host.ui.vbox()
    private val label = host.ui.text("", 14f)

    init {
        val ui = host.ui
        view.addView(ui.section("Папка для результатов"))
        val b = ui.button("Выбрать папку", "orange")
        b.setOnClickListener { host.pickFolder() }
        view.addView(b, ui.lp(MATCH, WRAP))
        view.addView(label, ui.lp(MATCH, WRAP, top = 4))
        host.folderListeners += { update(host) }
        update(host)
    }

    private fun update(host: Host) {
        label.text = host.treeUri()?.let { "Папка: " + (it.lastPathSegment ?: it.toString()) } ?: "Папка не выбрана"
    }
}
