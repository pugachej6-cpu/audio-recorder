package com.example.recorder

import android.content.Context
import android.content.SharedPreferences
import org.json.JSONObject
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup
import android.widget.AdapterView
import android.widget.ArrayAdapter
import android.widget.Button
import android.widget.LinearLayout
import android.widget.Spinner
import android.widget.TextView
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

const val MATCH = ViewGroup.LayoutParams.MATCH_PARENT
const val WRAP = ViewGroup.LayoutParams.WRAP_CONTENT

/** Цветные глянцевые кнопки в стиле Súper Calendario и вспомогательные элементы. */
class Ui(val ctx: Context) {
    fun dp(v: Int) = (v * ctx.resources.displayMetrics.density).toInt()

    // верх глянца, основной цвет, рамка, цвет текста
    private val palette = mapOf(
        "red" to intArrayOf(0xFFFF5252.toInt(), 0xFFD40019.toInt(), 0xFF8A0010.toInt(), Color.WHITE),
        "green" to intArrayOf(0xFF62E656.toInt(), 0xFF13A013.toInt(), 0xFF0B6B0B.toInt(), Color.WHITE),
        "purple" to intArrayOf(0xFFC28FFF.toInt(), 0xFF7A2FE0.toInt(), 0xFF4B1A94.toInt(), Color.WHITE),
        "navy" to intArrayOf(0xFF4169DA.toInt(), 0xFF10307F.toInt(), 0xFF0A1E52.toInt(), Color.WHITE),
        "orange" to intArrayOf(0xFFFFB266.toInt(), 0xFFF07000.toInt(), 0xFFA04800.toInt(), Color.WHITE),
        "blue" to intArrayOf(0xFF5CB4FF.toInt(), 0xFF1769D6.toInt(), 0xFF0B3F8C.toInt(), Color.WHITE),
        "yellow" to intArrayOf(0xFFFFF07A.toInt(), 0xFFFFD000.toInt(), 0xFFC99A00.toInt(), 0xFF1A1A1A.toInt()),
        "white" to intArrayOf(0xFFFFFFFF.toInt(), 0xFFE6F1FA.toInt(), 0xFFB3CFE6.toInt(), 0xFF1A1A1A.toInt()),
        "grey" to intArrayOf(0xFFE6F0F8.toInt(), 0xFFBDD0E0.toInt(), 0xFF9DB5C8.toInt(), 0xFF1A1A1A.toInt()),
        "off" to intArrayOf(0xFFF4F4F4.toInt(), 0xFFDCDCDC.toInt(), 0xFFBBBBBB.toInt(), 0xFF8A8A8A.toInt())
    )

    fun gradient(top: Int, base: Int, stroke: Int, strokeDp: Int, radiusDp: Int) =
        GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM, intArrayOf(top, base)).apply {
            cornerRadius = dp(radiusDp).toFloat()
            setStroke(dp(strokeDp), stroke)
        }

    fun skin(b: Button, color: String, selected: Boolean = false) {
        val c = palette[color] ?: palette["white"]!!
        b.background = gradient(c[0], c[1], if (selected) 0xFFFFC800.toInt() else c[2], if (selected) 4 else 2, 16)
        b.setTextColor(c[3])
        b.setShadowLayer(3f, 1f, 2f, if (c[3] == Color.WHITE) c[2] else Color.TRANSPARENT)
    }

    fun button(text: String, color: String, sizeSp: Float = 15f, heightDp: Int = 48): Button =
        Button(ctx).apply {
            this.text = text
            isAllCaps = false
            textSize = sizeSp
            typeface = Typeface.DEFAULT_BOLD
            stateListAnimator = null
            minimumHeight = dp(heightDp)
            minHeight = dp(heightDp)
            setPadding(dp(10), dp(6), dp(10), dp(8))
            skin(this, color)
            setOnTouchListener { v, e ->
                when (e.action) {
                    MotionEvent.ACTION_DOWN -> v.alpha = 0.82f
                    MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> v.alpha = 1f
                }
                false
            }
        }

    fun lp(w: Int, h: Int, top: Int = 0, bottom: Int = 0, left: Int = 0, right: Int = 0, weight: Float = 0f) =
        LinearLayout.LayoutParams(w, h, weight).apply { setMargins(dp(left), dp(top), dp(right), dp(bottom)) }

    fun vbox() = LinearLayout(ctx).apply { orientation = LinearLayout.VERTICAL }

    fun section(text: String) = TextView(ctx).apply {
        this.text = text
        textSize = 16f
        typeface = Typeface.DEFAULT_BOLD
        setTextColor(0xFF0B3F8C.toInt())
        layoutParams = lp(MATCH, WRAP, top = 12, bottom = 4)
    }

    fun text(text: String, sizeSp: Float = 14f, bold: Boolean = false, color: Int = 0xFF1A1A1A.toInt()) =
        TextView(ctx).apply {
            this.text = text; textSize = sizeSp; setTextColor(color)
            if (bold) typeface = Typeface.DEFAULT_BOLD
        }

    fun makeAdapter(items: List<String>) = object : ArrayAdapter<String>(
        ctx, android.R.layout.simple_spinner_dropdown_item, items
    ) {
        override fun getView(pos: Int, v: View?, p: ViewGroup): View =
            (super.getView(pos, v, p) as TextView).apply {
                textSize = 15f; typeface = Typeface.DEFAULT_BOLD; setTextColor(0xFF1A1A1A.toInt())
            }

        override fun getDropDownView(pos: Int, v: View?, p: ViewGroup): View =
            (super.getDropDownView(pos, v, p) as TextView).apply {
                textSize = 15f; setTextColor(0xFF1A1A1A.toInt()); setPadding(dp(14), dp(13), dp(14), dp(13))
            }
    }

    /** Выпадающий список в белой плашке с голубой рамкой. */
    fun card(items: List<String>, selected: Int = 0): Pair<LinearLayout, Spinner> {
        val sp = Spinner(ctx).apply { adapter = makeAdapter(items); setSelection(selected) }
        val box = LinearLayout(ctx).apply {
            setPadding(dp(6), dp(2), dp(6), dp(2))
            background = GradientDrawable().apply {
                setColor(Color.WHITE); cornerRadius = dp(14).toFloat(); setStroke(dp(2), 0xFF8FB8D8.toInt())
            }
            addView(sp, LinearLayout.LayoutParams(MATCH, dp(46)))
            layoutParams = lp(MATCH, WRAP)
        }
        return box to sp
    }

    fun toggle(options: List<Triple<String, String, String>>, perRow: Int = 0, onChange: (String) -> Unit = {}) =
        ToggleGroup(this, options, perRow, onChange)
}

/** Цветные переключатели вместо радиокнопок: выбранный получает золотую рамку и галочку. */
class ToggleGroup(
    private val ui: Ui, private val options: List<Triple<String, String, String>>,
    perRow: Int, private val onChange: (String) -> Unit
) : LinearLayout(ui.ctx) {
    private val buttons = LinkedHashMap<String, Button>()
    var value: String = options.first().first
        private set

    init {
        orientation = LinearLayout.VERTICAL
        val per = if (perRow > 0) perRow else options.size
        var row: LinearLayout? = null
        options.forEachIndexed { i, (v, label, color) ->
            if (i % per == 0) {
                row = LinearLayout(ui.ctx).apply { orientation = LinearLayout.HORIZONTAL }
                addView(row, LinearLayout.LayoutParams(MATCH, WRAP))
            }
            val b = ui.button(label, color, sizeSp = 14f, heightDp = 50)
            b.setOnClickListener { select(v, true) }
            buttons[v] = b
            row!!.addView(b, ui.lp(0, WRAP, top = 2, bottom = 2, left = 2, right = 2, weight = 1f))
        }
        select(value, false)
    }

    fun select(v: String, notify: Boolean = false) {
        if (!buttons.containsKey(v)) return
        value = v
        options.forEach { (k, label, color) ->
            val b = buttons[k]!!
            ui.skin(b, color, selected = (k == v))
            b.text = (if (k == v) "✔ " else "") + label
        }
        if (notify) onChange(v)
    }
}

/** Подпись + выпадающий список; хранит значения отдельно от подписей. */
class Combo(val ui: Ui, title: String, items: List<Pair<String, String>>, selected: Int = 0) {
    val view = ui.vbox()
    private val spinner: Spinner
    private var values: List<String> = items.map { it.first }
    private var last = selected
    var onChange: (() -> Unit)? = null

    init {
        view.addView(ui.section(title))
        val (box, sp) = ui.card(items.map { it.second }, selected)
        spinner = sp
        view.addView(box)
        spinner.onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
            override fun onItemSelected(p: AdapterView<*>?, v: View?, pos: Int, id: Long) {
                if (pos != last) { last = pos; onChange?.invoke() }
            }

            override fun onNothingSelected(p: AdapterView<*>?) {}
        }
    }

    val value: String get() = values.getOrElse(spinner.selectedItemPosition) { values.first() }

    fun select(v: String) {
        val i = values.indexOf(v)
        if (i >= 0) { last = i; spinner.setSelection(i) }
    }

    fun setItems(items: List<Pair<String, String>>, keep: String? = null) {
        val k = keep ?: value
        values = items.map { it.first }
        spinner.adapter = ui.makeAdapter(items.map { it.second })
        val i = values.indexOf(k).let { if (it >= 0) it else 0 }
        last = i
        spinner.setSelection(i)
    }

    fun visible(b: Boolean) { view.visibility = if (b) View.VISIBLE else View.GONE }
}

private val FMT_LABELS = mapOf(
    "wav" to "WAV — без потерь", "flac" to "FLAC — без потерь", "mp3" to "MP3", "aac" to "AAC (.m4a)",
    "alac" to "ALAC (.m4a, без потерь)", "opus" to "Opus", "ogg" to "Ogg Vorbis", "wma" to "WMA",
    "aiff" to "AIFF — без потерь", "ac3" to "AC3", "mp2" to "MP2"
)
private val CODEC_LABELS = mapOf("h264" to "H.264", "h265" to "H.265 / HEVC", "vp9" to "VP9", "av1" to "AV1", "mpeg4" to "MPEG-4")
val RES_NAMES: List<String> get() = Core.RESOLUTIONS.keys.toList()
private val SPEEDS = listOf("ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow")

/** Все настройки формата и качества, как на вкладках Windows-программы. */
class SettingsPanel(
    val ui: Ui, showRate: Boolean, showFps: Boolean, showSpeed: Boolean,
    private val prefs: SharedPreferences? = null, private val key: String = ""
) {
    val view = ui.vbox()
    private val preset = Combo(ui, "Качество", Core.PRESETS.keys.map { it to it }, 3)
    private val fmt = Combo(ui, "Формат звука", fmtItems())
    private val bits = Combo(ui, "Глубина звука, бит", listOf("16" to "16", "24" to "24", "32" to "32"))
    private val abr = Combo(ui, "Битрейт сжатого звука", listOf("96k", "128k", "192k", "256k", "320k").map { it to it })
    private val rate = Combo(ui, "Частота дискретизации", listOf("0" to "Как в исходнике", "44100" to "44100 Гц",
        "48000" to "48000 Гц", "96000" to "96000 Гц", "192000" to "192000 Гц"))
    private val container = Combo(ui, "Видеоконтейнер", Core.VIDEO_CONTAINERS.map { it to it })
    private val codec = Combo(ui, "Видеокодек", codecItems("mkv"))
    private val crf = Combo(ui, "Качество видео (CRF, 0 = без потерь)",
        listOf("0", "12", "16", "18", "23", "28", "35").map { it to it })
    private val res = Combo(ui, "Разрешение видео", RES_NAMES.map { it to it })
    private val fps = Combo(ui, "Частота кадров", listOf("15", "24", "25", "30", "50", "60", "120").map { it to it })
    private val speed = Combo(ui, "Скорость кодирования (x264/x265)", SPEEDS.map { it to it })
    private val notes = ui.text("", 13f, false, 0xFFB00014.toInt())
    private val audioBox = ui.vbox()
    private val videoBox = ui.vbox()
    private var showsVideo = true

    private fun fmtItems() = Core.AUDIO_FORMATS.keys.map {
        it to (FMT_LABELS[it] ?: it) + (if (Core.resolveAudio(it) != it) "  ⚠ нет в сборке" else "")
    }

    private fun codecItems(container: String) = (Core.CONTAINER_CODECS[container] ?: listOf("mpeg4")).map {
        it to (CODEC_LABELS[it] ?: it) + (if (!Core.codecAvailable(it)) "  ⚠ нет в сборке" else "")
    }

    init {
        view.addView(preset.view)
        for (c in listOf(fmt, bits, abr)) audioBox.addView(c.view)
        if (showRate) audioBox.addView(rate.view)
        view.addView(audioBox)
        for (c in listOf(container, codec, crf, res)) videoBox.addView(c.view)
        if (showFps) videoBox.addView(fps.view)
        if (showSpeed) videoBox.addView(speed.view)
        view.addView(videoBox)
        view.addView(notes)
        preset.onChange = { applyPreset(); persist() }
        container.onChange = { codec.setItems(codecItems(container.value)); refreshNotes(); persist() }
        for (c in listOf(fmt, codec)) c.onChange = { refreshNotes(); persist() }
        for (c in listOf(bits, abr, rate, crf, res, fps, speed)) c.onChange = { persist() }
        applyPreset()
        restore()
    }

    private val named get() = listOf("preset" to preset, "fmt" to fmt, "bits" to bits, "abr" to abr, "rate" to rate,
        "container" to container, "codec" to codec, "crf" to crf, "res" to res, "fps" to fps, "speed" to speed)

    /** Запоминает выбранные настройки, чтобы при следующем запуске они были теми же. */
    private fun persist() {
        val p = prefs ?: return
        val j = JSONObject()
        for ((k, c) in named) j.put(k, c.value)
        p.edit().putString("settings_$key", j.toString()).apply()
    }

    private fun restore() {
        val p = prefs ?: return
        val raw = p.getString("settings_$key", null) ?: return
        try {
            val j = JSONObject(raw)
            preset.select(j.optString("preset", preset.value))
            container.select(j.optString("container", container.value))
            codec.setItems(codecItems(container.value), j.optString("codec", codec.value))
            for ((k, c) in named) if (k != "preset" && k != "container" && k != "codec" && j.has(k)) c.select(j.getString(k))
            refreshNotes()
        } catch (_: Exception) { }
    }

    fun applyPreset() {
        val p = Core.PRESETS[preset.value] ?: return
        bits.select(p.bits.toString()); fmt.select(p.fmt); abr.select(p.abr); crf.select(p.crf.toString())
        fps.select(p.fps.toString()); speed.select(p.vpreset); container.select(p.container)
        codec.setItems(codecItems(p.container), p.vcodec); res.select(Core.NATIVE)
        refreshNotes()
    }

    /** Вызывается, когда стало известно, какие кодировщики есть в ffmpeg. */
    fun refreshAvailability() {
        fmt.setItems(fmtItems()); codec.setItems(codecItems(container.value)); refreshNotes()
    }

    fun showAudio(b: Boolean) { audioBox.visibility = if (b) View.VISIBLE else View.GONE }
    fun showVideo(b: Boolean) { showsVideo = b; videoBox.visibility = if (b) View.VISIBLE else View.GONE; refreshNotes() }

    private fun refreshNotes() {
        val n = Core.fallbackNotes(get(), showsVideo)
        notes.text = if (n.isEmpty()) "" else "Замена: " + n.joinToString("; ")
    }

    fun get(): Cfg = Cfg(
        bits = bits.value.toInt(), fmt = fmt.value, abr = abr.value, container = container.value,
        vcodec = codec.value, crf = crf.value.toInt(), res = res.value, vpreset = speed.value,
        rate = rate.value.toInt().let { if (it == 0) null else it }, fps = fps.value.toInt()
    )
}

/** Выбор области кадра: тяните рамку, углы меняют размер. */
class RegionPicker(ctx: Context, private val onChange: (Crop) -> Unit) : View(ctx) {
    var crop = Crop(0.0, 0.0, 1.0, 1.0)
        set(v) { field = v; invalidate() }
    var aspect = 9f / 19.5f
    private val screen = RectF()
    private val bg = Paint().apply { color = 0xFF1B2733.toInt() }
    private val shade = Paint().apply { color = 0x66000000 }
    private val line = Paint().apply { color = 0xFFFFC800.toInt(); style = Paint.Style.STROKE; strokeWidth = 5f; isAntiAlias = true }
    private val dot = Paint().apply { color = 0xFFFFC800.toInt(); isAntiAlias = true }
    private var mode = 0           // 0 нет, 1 перенос, 2..5 углы TL TR BL BR
    private var sx = 0f; private var sy = 0f; private var start = Crop(0.0, 0.0, 1.0, 1.0)

    override fun onMeasure(wSpec: Int, hSpec: Int) {
        val w = MeasureSpec.getSize(wSpec)
        setMeasuredDimension(w, (ctx().resources.displayMetrics.density * 250).toInt())
    }

    private fun ctx() = context

    private fun layoutScreen() {
        val pad = 8f
        val aw = width - 2 * pad; val ah = height - 2 * pad
        var w = ah * aspect; var h = ah
        if (w > aw) { w = aw; h = aw / aspect }
        screen.set((width - w) / 2, (height - h) / 2, (width + w) / 2, (height + h) / 2)
    }

    private fun sel(): RectF = RectF(
        screen.left + (crop.x * screen.width()).toFloat(), screen.top + (crop.y * screen.height()).toFloat(),
        screen.left + ((crop.x + crop.w) * screen.width()).toFloat(), screen.top + ((crop.y + crop.h) * screen.height()).toFloat()
    )

    override fun onDraw(c: Canvas) {
        layoutScreen()
        c.drawRoundRect(screen, 16f, 16f, bg)
        val s = sel()
        c.drawRect(screen.left, screen.top, screen.right, s.top, shade)
        c.drawRect(screen.left, s.bottom, screen.right, screen.bottom, shade)
        c.drawRect(screen.left, s.top, s.left, s.bottom, shade)
        c.drawRect(s.right, s.top, screen.right, s.bottom, shade)
        c.drawRect(s, line)
        for ((x, y) in listOf(s.left to s.top, s.right to s.top, s.left to s.bottom, s.right to s.bottom)) c.drawCircle(x, y, 14f, dot)
    }

    override fun onTouchEvent(e: MotionEvent): Boolean {
        layoutScreen()
        val s = sel(); val r = 48f
        when (e.action) {
            MotionEvent.ACTION_DOWN -> {
                sx = e.x; sy = e.y; start = crop
                mode = when {
                    abs(e.x - s.left) < r && abs(e.y - s.top) < r -> 2
                    abs(e.x - s.right) < r && abs(e.y - s.top) < r -> 3
                    abs(e.x - s.left) < r && abs(e.y - s.bottom) < r -> 4
                    abs(e.x - s.right) < r && abs(e.y - s.bottom) < r -> 5
                    s.contains(e.x, e.y) -> 1
                    else -> 0
                }
                parent?.requestDisallowInterceptTouchEvent(true)
                return true
            }
            MotionEvent.ACTION_MOVE -> {
                val dx = ((e.x - sx) / screen.width()).toDouble(); val dy = ((e.y - sy) / screen.height()).toDouble()
                var x0 = start.x; var y0 = start.y; var x1 = start.x + start.w; var y1 = start.y + start.h
                when (mode) {
                    1 -> { val nx = (x0 + dx).coerceIn(0.0, 1.0 - start.w); val ny = (y0 + dy).coerceIn(0.0, 1.0 - start.h)
                        x1 = nx + start.w; y1 = ny + start.h; x0 = nx; y0 = ny }
                    2 -> { x0 += dx; y0 += dy }
                    3 -> { x1 += dx; y0 += dy }
                    4 -> { x0 += dx; y1 += dy }
                    5 -> { x1 += dx; y1 += dy }
                    else -> return true
                }
                x0 = x0.coerceIn(0.0, 1.0); x1 = x1.coerceIn(0.0, 1.0); y0 = y0.coerceIn(0.0, 1.0); y1 = y1.coerceIn(0.0, 1.0)
                if (x1 - x0 < 0.1) { if (mode == 2 || mode == 4) x0 = x1 - 0.1 else x1 = x0 + 0.1 }
                if (y1 - y0 < 0.1) { if (mode == 2 || mode == 3) y0 = y1 - 0.1 else y1 = y0 + 0.1 }
                crop = Crop(max(0.0, x0), max(0.0, y0), min(1.0, x1) - max(0.0, x0), min(1.0, y1) - max(0.0, y0))
                onChange(crop)
                return true
            }
            MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> { mode = 0; return true }
        }
        return true
    }
}
