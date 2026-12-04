package com.example.recorder

import android.Manifest
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.media.projection.MediaProjectionManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.util.DisplayMetrics
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup
import android.widget.*

class MainActivity : Activity() {
    private val RC_TREE = 1
    private val RC_CAPTURE = 2
    private val RC_PERM = 3

    private lateinit var folderText: TextView
    private lateinit var qualitySpinner: Spinner
    private lateinit var formatSpinner: Spinner
    private lateinit var resSpinner: Spinner
    private lateinit var fpsSpinner: Spinner
    private lateinit var vformatSpinner: Spinner
    private lateinit var btn: Button
    private lateinit var status: TextView
    private val modeButtons = ArrayList<Button>()
    private val audioViews = ArrayList<View>()
    private val videoViews = ArrayList<View>()
    private var treeUri: Uri? = null
    private var modeIndex = 0

    private val modes = arrayOf("audio", "screen_audio", "screen")
    private val modeLabels = arrayOf("Только звук", "Экран + звук", "Только экран")
    private val modeColors = arrayOf("blue", "purple", "red")

    private val qualities = arrayOf("max", "high", "medium", "low")
    private val qualityLabels = arrayOf(
        "Максимальное (звук WAV 96 кГц float; видео макс. битрейт)", "Высокое", "Среднее", "Низкое"
    )
    private val formats = arrayOf("wav", "aac", "opus")
    private val formatLabels = arrayOf(
        "WAV — без потерь (большие файлы)",
        "AAC .m4a — сжатый, играет везде",
        "Opus .ogg — сжатый, лучший звук при малом размере"
    )
    // стандартные разрешения по короткой стороне; 0 = как на экране
    private val resValues = intArrayOf(0, 2160, 1440, 1080, 720, 480, 360, 240)
    private val resLabels = arrayOf(
        "Как на экране", "2160p (4K)", "1440p (QHD)", "1080p (Full HD)",
        "720p (HD)", "480p", "360p", "240p"
    )
    private val fpsValues = intArrayOf(60, 50, 30, 25, 24, 15)
    private val vformats = arrayOf("h264", "h265", "vp9")
    private val vformatLabels = arrayOf(
        "MP4 · H.264 (играет везде)",
        "MP4 · H.265 / HEVC (меньше размер)",
        "WebM · VP9 (если поддерживает телефон)"
    )

    // ---------------- стиль: цветные глянцевые кнопки как в Súper Calendario
    private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()

    // верх глянца, основной цвет, рамка, цвет текста
    private val palette = mapOf(
        "red" to intArrayOf(0xFFFF5252.toInt(), 0xFFD40019.toInt(), 0xFF8A0010.toInt(), Color.WHITE),
        "green" to intArrayOf(0xFF62E656.toInt(), 0xFF13A013.toInt(), 0xFF0B6B0B.toInt(), Color.WHITE),
        "purple" to intArrayOf(0xFFC28FFF.toInt(), 0xFF7A2FE0.toInt(), 0xFF4B1A94.toInt(), Color.WHITE),
        "navy" to intArrayOf(0xFF4169DA.toInt(), 0xFF10307F.toInt(), 0xFF0A1E52.toInt(), Color.WHITE),
        "orange" to intArrayOf(0xFFFFB266.toInt(), 0xFFF07000.toInt(), 0xFFA04800.toInt(), Color.WHITE),
        "blue" to intArrayOf(0xFF5CB4FF.toInt(), 0xFF1769D6.toInt(), 0xFF0B3F8C.toInt(), Color.WHITE),
        "yellow" to intArrayOf(0xFFFFF07A.toInt(), 0xFFFFD000.toInt(), 0xFFC99A00.toInt(), 0xFF1A1A1A.toInt())
    )

    private fun gradient(top: Int, base: Int, stroke: Int, strokeDp: Int, radiusDp: Int) =
        GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM, intArrayOf(top, base)).apply {
            cornerRadius = dp(radiusDp).toFloat()
            setStroke(dp(strokeDp), stroke)
        }

    private fun paint(b: Button, color: String, selected: Boolean = false) {
        val c = palette[color]!!
        b.background = gradient(c[0], c[1], if (selected) 0xFFFFC800.toInt() else c[2], if (selected) 4 else 2, 16)
        b.setTextColor(c[3])
        b.setShadowLayer(3f, 1f, 2f, if (c[3] == Color.WHITE) c[2] else Color.TRANSPARENT)
    }

    private fun colorButton(text: String, color: String, sizeSp: Float = 16f, heightDp: Int = 54): Button =
        Button(this).apply {
            this.text = text
            isAllCaps = false
            textSize = sizeSp
            typeface = Typeface.DEFAULT_BOLD
            stateListAnimator = null
            minimumHeight = dp(heightDp)
            minHeight = dp(heightDp)
            setPadding(dp(10), dp(6), dp(10), dp(8))
            paint(this, color)
            setOnTouchListener { v, e ->
                when (e.action) {
                    MotionEvent.ACTION_DOWN -> v.alpha = 0.82f
                    MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> v.alpha = 1f
                }
                false
            }
        }

    private fun lp(w: Int, h: Int, top: Int = 0, bottom: Int = 0, left: Int = 0, right: Int = 0, weight: Float = 0f) =
        LinearLayout.LayoutParams(w, h, weight).apply { setMargins(dp(left), dp(top), dp(right), dp(bottom)) }

    private fun section(text: String) = TextView(this).apply {
        this.text = text
        textSize = 17f
        typeface = Typeface.DEFAULT_BOLD
        setTextColor(0xFF0B3F8C.toInt())
        layoutParams = lp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, top = 14, bottom = 4)
    }

    private fun comboAdapter(items: Array<String>) = object : ArrayAdapter<String>(
        this, android.R.layout.simple_spinner_dropdown_item, items
    ) {
        override fun getView(pos: Int, v: View?, p: ViewGroup): View =
            (super.getView(pos, v, p) as TextView).apply {
                textSize = 16f; typeface = Typeface.DEFAULT_BOLD; setTextColor(0xFF1A1A1A.toInt())
            }

        override fun getDropDownView(pos: Int, v: View?, p: ViewGroup): View =
            (super.getDropDownView(pos, v, p) as TextView).apply {
                textSize = 16f; setTextColor(0xFF1A1A1A.toInt()); setPadding(dp(14), dp(14), dp(14), dp(14))
            }
    }

    /** Выпадающий список в белой плашке с голубой рамкой. */
    private fun card(items: Array<String>, selected: Int = 0): Pair<LinearLayout, Spinner> {
        val sp = Spinner(this).apply { adapter = comboAdapter(items); setSelection(selected) }
        val box = LinearLayout(this).apply {
            setPadding(dp(6), dp(4), dp(6), dp(4))
            background = GradientDrawable().apply {
                setColor(Color.WHITE); cornerRadius = dp(14).toFloat(); setStroke(dp(2), 0xFF8FB8D8.toInt())
            }
            addView(sp, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(48)))
            layoutParams = lp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        return box to sp
    }

    override fun onCreate(b: Bundle?) {
        super.onCreate(b)
        val page = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }

        // ---- красный баннер: логотип Panacea Universal слева, золотой заголовок
        val banner = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(14), dp(12), dp(14), dp(12))
            background = GradientDrawable(
                GradientDrawable.Orientation.TOP_BOTTOM, intArrayOf(0xFFF5202F.toInt(), 0xFFB00014.toInt())
            )
        }
        banner.addView(ImageView(this).apply {
            setImageResource(R.drawable.panacea_logo)
            adjustViewBounds = true
            scaleType = ImageView.ScaleType.FIT_START
            layoutParams = lp(dp(125), ViewGroup.LayoutParams.WRAP_CONTENT)
        })
        banner.addView(TextView(this).apply {
            text = "Audio Video Recorder"
            textSize = 27f
            typeface = Typeface.DEFAULT_BOLD
            gravity = Gravity.CENTER
            setTextColor(0xFFFFD43B.toInt())
            setShadowLayer(8f, 3f, 3f, 0xFF6B3A00.toInt())
            layoutParams = lp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, top = 2)
        })
        banner.addView(TextView(this).apply {
            text = "Запись звука и экрана"
            textSize = 14f
            typeface = Typeface.DEFAULT_BOLD
            gravity = Gravity.CENTER
            setTextColor(Color.WHITE)
        })
        page.addView(banner, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        page.addView(View(this).apply { setBackgroundColor(0xFFF5A800.toInt()) }, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(4)))

        val body = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(16), dp(6), dp(16), dp(24))
        }
        page.addView(body, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))

        // ---- режимы: три цветные кнопки
        body.addView(section("Что записывать"))
        val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        for (i in modes.indices) {
            val mb = colorButton(modeLabels[i], modeColors[i], sizeSp = 15f, heightDp = 56)
            mb.setOnClickListener { selectMode(i) }
            modeButtons += mb
            row.addView(mb, lp(0, ViewGroup.LayoutParams.WRAP_CONTENT, left = 2, right = 2, weight = 1f))
        }
        body.addView(row, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))

        // ---- папка
        body.addView(section("Папка для записей"))
        val pick = colorButton("Выбрать папку", "orange")
        body.addView(pick, lp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        folderText = TextView(this).apply {
            text = "Папка не выбрана"; textSize = 15f; setTextColor(0xFF1A1A1A.toInt())
            layoutParams = lp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, top = 6)
        }
        body.addView(folderText)

        // ---- настройки
        body.addView(section("Качество"))
        val (qBox, qSp) = card(qualityLabels); qualitySpinner = qSp; body.addView(qBox)

        val fLabel = section("Формат звука"); val (fBox, fSp) = card(formatLabels); formatSpinner = fSp
        body.addView(fLabel); body.addView(fBox); audioViews += listOf(fLabel, fBox)

        val rLabel = section("Разрешение видео"); val (rBox, rSp) = card(resLabels, 3); resSpinner = rSp
        val pLabel = section("Частота кадров"); val (pBox, pSp) = card(Array(fpsValues.size) { "${fpsValues[it]} кадров/с" }, 2); fpsSpinner = pSp
        val vLabel = section("Формат видео"); val (vBox, vSp) = card(vformatLabels); vformatSpinner = vSp
        for (v in listOf(rLabel, rBox, pLabel, pBox, vLabel, vBox)) { body.addView(v); videoViews += v }

        // ---- большая кнопка записи
        btn = colorButton("● Начать запись", "green", sizeSp = 21f, heightDp = 66)
        body.addView(btn, lp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, top = 20))
        status = TextView(this).apply {
            textSize = 15f; setTextColor(0xFF1A1A1A.toInt()); gravity = Gravity.START
            layoutParams = lp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, top = 10)
        }
        body.addView(status)

        setContentView(ScrollView(this).apply {
            setBackgroundColor(0xFFE4F2FB.toInt()); isFillViewport = true; addView(page)
        })
        selectMode(0)

        val prefs = getSharedPreferences("p", Context.MODE_PRIVATE)
        prefs.getString("tree", null)?.let {
            treeUri = Uri.parse(it)
            if (contentResolver.persistedUriPermissions.any { p -> p.uri == treeUri }) {
                folderText.text = "Папка: " + treeUri!!.lastPathSegment
            } else treeUri = null
        }

        pick.setOnClickListener {
            val i = Intent(Intent.ACTION_OPEN_DOCUMENT_TREE).addFlags(
                Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION or
                    Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION
            )
            startActivityForResult(i, RC_TREE)
        }
        btn.setOnClickListener {
            if (running()) {
                stopService(Intent(this, RecorderService::class.java))
                stopService(Intent(this, ScreenRecorderService::class.java))
                refresh()
            } else if (treeUri == null) {
                Toast.makeText(this, "Сначала выберите папку", Toast.LENGTH_SHORT).show()
            } else askPermissions()
        }
    }

    /** Выбранный режим подсвечивается золотой рамкой; показываем только нужные настройки. */
    private fun selectMode(i: Int) {
        modeIndex = i
        for (k in modeButtons.indices) {
            paint(modeButtons[k], modeColors[k], selected = (k == i))
            modeButtons[k].text = (if (k == i) "✔ " else "") + modeLabels[k]
        }
        val audioOnly = modes[i] == "audio"
        for (v in audioViews) v.visibility = if (audioOnly) View.VISIBLE else View.GONE
        for (v in videoViews) v.visibility = if (audioOnly) View.GONE else View.VISIBLE
    }

    private fun running() = RecorderService.isRunning || ScreenRecorderService.isRunning

    override fun onResume() { super.onResume(); refresh() }

    private fun refresh() {
        btn.postDelayed({
            val on = running()
            btn.text = if (on) "■ Остановить и сохранить" else "● Начать запись"
            paint(btn, if (on) "red" else "green")
            status.text = if (on) "Идёт запись. Включите музыку/видео в любом приложении." else ""
        }, 400)
    }

    private fun askPermissions() {
        val need = mutableListOf<String>()
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED)
            need += Manifest.permission.RECORD_AUDIO
        if (Build.VERSION.SDK_INT >= 33 &&
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
            need += Manifest.permission.POST_NOTIFICATIONS
        if (need.isEmpty()) requestCapture() else requestPermissions(need.toTypedArray(), RC_PERM)
    }

    override fun onRequestPermissionsResult(code: Int, perms: Array<out String>, res: IntArray) {
        super.onRequestPermissionsResult(code, perms, res)
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) requestCapture()
        else Toast.makeText(this, "Нужно разрешение на микрофон/запись звука", Toast.LENGTH_LONG).show()
    }

    private fun requestCapture() {
        val mpm = getSystemService(MediaProjectionManager::class.java)
        startActivityForResult(mpm.createScreenCaptureIntent(), RC_CAPTURE)
    }

    @Suppress("DEPRECATION")
    override fun onActivityResult(req: Int, res: Int, data: Intent?) {
        super.onActivityResult(req, res, data)
        if (req == RC_TREE && res == RESULT_OK && data?.data != null) {
            treeUri = data.data
            contentResolver.takePersistableUriPermission(
                treeUri!!, Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
            getSharedPreferences("p", Context.MODE_PRIVATE).edit().putString("tree", treeUri.toString()).apply()
            folderText.text = "Папка: " + treeUri!!.lastPathSegment
        } else if (req == RC_CAPTURE && res == RESULT_OK && data != null) {
            val mode = modes[modeIndex]
            val dm = DisplayMetrics()
            windowManager.defaultDisplay.getRealMetrics(dm)
            val svc = if (mode == "audio") RecorderService::class.java else ScreenRecorderService::class.java
            val i = Intent(this, svc).apply {
                putExtra("code", res); putExtra("data", data)
                putExtra("tree", treeUri.toString())
                putExtra("mode", mode)
                putExtra("quality", qualities[qualitySpinner.selectedItemPosition])
                putExtra("format", formats[formatSpinner.selectedItemPosition])
                putExtra("res", resValues[resSpinner.selectedItemPosition])
                putExtra("fps", fpsValues[fpsSpinner.selectedItemPosition])
                putExtra("vformat", vformats[vformatSpinner.selectedItemPosition])
                putExtra("sw", dm.widthPixels); putExtra("sh", dm.heightPixels); putExtra("dpi", dm.densityDpi)
            }
            startForegroundService(i); refresh()
        }
    }
}
