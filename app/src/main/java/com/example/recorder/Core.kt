package com.example.recorder

import com.arthenica.ffmpegkit.FFmpegKit
import com.arthenica.ffmpegkit.FFprobeKit
import com.arthenica.ffmpegkit.ReturnCode
import org.json.JSONObject
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

class FfError(msg: String) : Exception(msg)

data class Cfg(
    var bits: Int = 24, var fmt: String = "flac", var abr: String = "320k",
    var container: String = "mkv", var vcodec: String = "h264", var crf: Int = 0,
    var res: String = Core.NATIVE, var vpreset: String = "ultrafast",
    var rate: Int? = null, var fps: Int = 30
) {
    fun toJson(): String = JSONObject().put("bits", bits).put("fmt", fmt).put("abr", abr)
        .put("container", container).put("vcodec", vcodec).put("crf", crf).put("res", res)
        .put("vpreset", vpreset).put("rate", rate ?: 0).put("fps", fps).toString()

    companion object {
        fun fromJson(s: String): Cfg {
            val j = JSONObject(s)
            return Cfg(
                j.getInt("bits"), j.getString("fmt"), j.getString("abr"), j.getString("container"),
                j.getString("vcodec"), j.getInt("crf"), j.getString("res"), j.getString("vpreset"),
                j.optInt("rate", 0).let { if (it == 0) null else it }, j.optInt("fps", 30)
            )
        }
    }
}

data class Clip(var path: String, var start: Double, var end: Double)

data class Media(
    val path: String, val duration: Double, val hasVideo: Boolean, val hasAudio: Boolean,
    val width: Int, val height: Int, val fps: Double, val rate: Int, val vcodec: String
)

/** Область кадра в долях от 0 до 1. */
data class Crop(val x: Double, val y: Double, val w: Double, val h: Double)

/** Состояние записи: его читает интерфейс. */
object RecState {
    @Volatile var phase = "idle"          // idle | recording | processing
    @Volatile var message = ""
    @Volatile var lastUri: android.net.Uri? = null
    @Volatile var lastName = ""
    @Volatile var service = ""           // audio | screen: какой сервис сейчас пишет (нужно плитке быстрых настроек)
    fun busy() = phase != "idle"
}

object Core {
    const val NATIVE = "Как на экране"

    val AUDIO_FORMATS = linkedMapOf(
        "wav" to ".wav", "flac" to ".flac", "mp3" to ".mp3", "aac" to ".m4a", "alac" to ".m4a",
        "opus" to ".opus", "ogg" to ".ogg", "wma" to ".wma", "aiff" to ".aiff", "ac3" to ".ac3", "mp2" to ".mp2"
    )
    private val AUDIO_ENCODER = mapOf(
        "flac" to "flac", "mp3" to "libmp3lame", "aac" to "aac", "alac" to "alac", "opus" to "libopus",
        "ogg" to "libvorbis", "wma" to "wmav2", "ac3" to "ac3", "mp2" to "mp2"
    )
    private val LIMITED_RATE = setOf("mp3", "ac3", "mp2", "opus", "wma", "aac")

    val VIDEO_CONTAINERS = listOf("mkv", "mp4", "mov", "avi", "webm", "ts")
    val CONTAINER_CODECS = mapOf(
        "mkv" to listOf("h264", "h265", "vp9", "av1", "mpeg4"),
        "mp4" to listOf("h264", "h265", "vp9", "av1", "mpeg4"),
        "mov" to listOf("h264", "h265", "mpeg4"),
        "avi" to listOf("h264", "mpeg4"),
        "webm" to listOf("vp9", "av1"),
        "ts" to listOf("h264", "h265", "mpeg4")
    )
    private val CONTAINER_AUDIO = mapOf("mp4" to "aac", "mov" to "aac", "avi" to "mp3", "webm" to "opus", "ts" to "aac")

    val AUDIO_EXT = "mp3 wav flac aac m4a ogg oga opus wma aiff aif ape alac amr ac3 eac3 dts mka mp2 wv weba caf au tta mpc spx m4b".split(" ")
    val VIDEO_EXT = "mp4 mkv avi mov wmv flv webm mpg mpeg m4v 3gp 3g2 ts mts m2ts vob ogv asf rm rmvb divx mxf f4v".split(" ")

    /** Стандартные разрешения (вписываются с сохранением пропорций, лишнее место — чёрные поля). */
    val RESOLUTIONS: LinkedHashMap<String, Pair<Int, Int>?> = linkedMapOf(
        NATIVE to null,
        "7680×4320 (8K UHD)" to (7680 to 4320), "5120×2880 (5K)" to (5120 to 2880),
        "4096×2160 (4K DCI)" to (4096 to 2160), "3840×2160 (4K UHD)" to (3840 to 2160),
        "3440×1440 (UWQHD 21:9)" to (3440 to 1440), "2560×1600 (WQXGA 16:10)" to (2560 to 1600),
        "2560×1440 (QHD / 2K)" to (2560 to 1440), "2560×1080 (UWFHD 21:9)" to (2560 to 1080),
        "1920×1200 (WUXGA 16:10)" to (1920 to 1200), "1920×1080 (Full HD)" to (1920 to 1080),
        "1680×1050 (WSXGA+ 16:10)" to (1680 to 1050), "1600×900 (HD+)" to (1600 to 900),
        "1440×900 (WXGA+ 16:10)" to (1440 to 900), "1366×768 (WXGA)" to (1366 to 768),
        "1280×1024 (SXGA 5:4)" to (1280 to 1024), "1280×800 (WXGA 16:10)" to (1280 to 800),
        "1280×720 (HD 720p)" to (1280 to 720), "1024×768 (XGA 4:3)" to (1024 to 768),
        "1024×576" to (1024 to 576), "854×480 (480p)" to (854 to 480), "800×600 (SVGA 4:3)" to (800 to 600),
        "640×360 (360p)" to (640 to 360), "426×240 (240p)" to (426 to 240)
    )

    class Preset(val bits: Int, val fmt: String, val abr: String, val crf: Int, val fps: Int,
                 val vpreset: String, val container: String, val vcodec: String)

    val PRESETS = linkedMapOf(
        "Низкое" to Preset(16, "mp3", "128k", 28, 24, "veryfast", "mp4", "h264"),
        "Среднее" to Preset(16, "aac", "192k", 23, 30, "veryfast", "mp4", "h264"),
        "Высокое" to Preset(24, "flac", "320k", 16, 30, "fast", "mkv", "h264"),
        "Максимальное" to Preset(32, "flac", "320k", 0, 60, "ultrafast", "mkv", "h264")
    )

    // ---------------------------------------------------------------- что умеет установленный ffmpeg
    @Volatile private var encoders: Set<String> = emptySet()

    fun detectEncoders() {
        if (encoders.isNotEmpty()) return
        try {
            val s = FFmpegKit.executeWithArguments(arrayOf("-hide_banner", "-encoders"))
            val re = Regex("^\\s[VAS][A-Za-z.]{5}\\s+(\\S+)")
            val found = HashSet<String>()
            for (line in (s.output ?: "").lines()) re.find(line)?.let { found.add(it.groupValues[1]) }
            encoders = found
        } catch (_: Throwable) { }
    }

    /** Если определить не удалось — считаем, что всё есть (ошибку покажет сам ffmpeg). */
    fun has(name: String) = encoders.isEmpty() || name in encoders

    fun resolveAudio(fmt: String): String {
        if (fmt == "wav" || fmt == "aiff") return fmt
        if (has(AUDIO_ENCODER[fmt] ?: return "aac")) return fmt
        for (f in listOf("aac", "flac", "wav")) if (f == "wav" || has(AUDIO_ENCODER[f]!!)) return f
        return "wav"
    }

    private fun codecEncoder(codec: String): String? = when (codec) {
        "h264" -> if (has("libx264")) "libx264" else null
        "h265" -> if (has("libx265")) "libx265" else null
        "vp9" -> if (has("libvpx-vp9")) "libvpx-vp9" else null
        "av1" -> listOf("libsvtav1", "libaom-av1", "librav1e").firstOrNull { has(it) }
        "mpeg4" -> if (has("mpeg4")) "mpeg4" else null
        else -> null
    }

    fun codecAvailable(codec: String) = codecEncoder(codec) != null

    /** Нужный кодек, а если кодировщика нет — ближайший доступный для этого контейнера. */
    fun resolveVideo(codec: String, container: String): String {
        val allowed = CONTAINER_CODECS[container] ?: listOf("mpeg4")
        val chain = when (codec) {
            "h264" -> listOf("h264", "mpeg4"); "h265" -> listOf("h265", "vp9", "mpeg4")
            "vp9" -> listOf("vp9", "av1"); "av1" -> listOf("av1", "vp9"); else -> listOf("mpeg4")
        } + allowed
        return chain.firstOrNull { it in allowed && codecAvailable(it) }
            ?: throw FfError("для контейнера $container в этой сборке ffmpeg нет подходящего видеокодера")
    }

    /** Что будет заменено из-за отсутствия кодировщиков (для подсказки пользователю). */
    fun fallbackNotes(cfg: Cfg, video: Boolean): List<String> {
        val n = ArrayList<String>()
        if (resolveAudio(cfg.fmt) != cfg.fmt) n += "звук ${cfg.fmt.uppercase()} недоступен в этой сборке ffmpeg → ${resolveAudio(cfg.fmt).uppercase()}"
        if (video) {
            val r = try { resolveVideo(cfg.vcodec, cfg.container) } catch (e: FfError) { return n + e.message!! }
            if (r != cfg.vcodec) n += "видеокодек ${cfg.vcodec.uppercase()} недоступен в этой сборке ffmpeg → ${r.uppercase()}"
        }
        return n
    }

    fun audioFmtForVideo(container: String, user: String): String {
        val forced = CONTAINER_AUDIO[container]
        val f = if (forced != null) forced else if (user == "wma") "flac" else user
        return resolveAudio(f)
    }

    fun ext(fmt: String) = AUDIO_FORMATS[resolveAudio(fmt)]!!

    // ---------------------------------------------------------------- аргументы ffmpeg
    fun audioArgs(fmt0: String, abr: String, bits: Int, rate: Int? = null): List<String> {
        val fmt = resolveAudio(fmt0)
        val a = ArrayList<String>()
        if (rate != null && (fmt !in LIMITED_RATE || rate in listOf(32000, 44100, 48000))) a += listOf("-ar", rate.toString())
        when (fmt) {
            "wav" -> a += listOf("-c:a", "pcm_s${bits}le")
            "aiff" -> a += listOf("-c:a", "pcm_s${bits}be")
            "flac" -> a += listOf("-c:a", "flac", "-compression_level", "12", "-sample_fmt", if (bits == 16) "s16" else "s32")
            "alac" -> a += listOf("-c:a", "alac", "-sample_fmt", if (bits == 16) "s16p" else "s32p")
            "mp3" -> a += listOf("-c:a", "libmp3lame", "-b:a", abr)
            "aac" -> a += listOf("-c:a", "aac", "-b:a", abr)
            "opus" -> a += listOf("-c:a", "libopus", "-b:a", abr)
            "ogg" -> a += listOf("-c:a", "libvorbis", "-q:a",
                mapOf("96k" to "2", "128k" to "4", "192k" to "6", "256k" to "8", "320k" to "10")[abr] ?: "8")
            "wma" -> a += listOf("-c:a", "wmav2", "-b:a", abr)
            "ac3" -> a += listOf("-c:a", "ac3", "-b:a", abr)
            "mp2" -> a += listOf("-c:a", "mp2", "-b:a", abr)
        }
        return a
    }

    fun scaleFilter(res: String?): String {
        val wh = RESOLUTIONS[res ?: NATIVE] ?: return "scale=trunc(iw/2)*2:trunc(ih/2)*2,setsar=1"
        return fitFilter(wh.first, wh.second)
    }

    fun fitFilter(w: Int, h: Int) =
        "scale=$w:$h:force_original_aspect_ratio=decrease:flags=lanczos,pad=$w:$h:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1"

    fun videoArgs(codec0: String, crf: Int, preset: String, container: String): List<String> {
        val codec = resolveVideo(codec0, container)
        return when (codec) {
            "h265" -> listOf("-c:v", "libx265", "-preset", preset, "-crf", crf.toString(), "-pix_fmt", "yuv420p") +
                (if (crf == 0) listOf("-x265-params", "lossless=1") else emptyList()) +
                (if (container == "mp4" || container == "mov") listOf("-tag:v", "hvc1") else emptyList())
            "vp9" -> listOf("-c:v", "libvpx-vp9", "-crf", minOf(crf, 63).toString(), "-b:v", "0", "-pix_fmt", "yuv420p",
                "-row-mt", "1", "-deadline", "good", "-cpu-used", "5") +
                (if (crf == 0) listOf("-lossless", "1") else emptyList())
            "av1" -> {
                val e = codecEncoder("av1")!!
                if (e == "libsvtav1") listOf("-c:v", e, "-crf", minOf(crf, 63).toString(), "-preset", "8", "-pix_fmt", "yuv420p")
                else listOf("-c:v", e, "-crf", minOf(crf, 63).toString(), "-b:v", "0", "-cpu-used", "8", "-row-mt", "1", "-pix_fmt", "yuv420p")
            }
            "mpeg4" -> listOf("-c:v", "mpeg4", "-q:v", (1 + crf * 12 / 51).coerceIn(1, 12).toString(), "-pix_fmt", "yuv420p")
            else -> listOf("-c:v", "libx264", "-preset", preset, "-crf", crf.toString(),
                "-pix_fmt", if (crf == 0) "yuv444p" else "yuv420p")
        }
    }

    // ---------------------------------------------------------------- запуск ffmpeg
    fun run(args: List<String>) {
        val s = FFmpegKit.executeWithArguments(args.toTypedArray())
        if (!ReturnCode.isSuccess(s.returnCode)) {
            val err = (s.output ?: "")
            AppLog.e("ffmpeg код ${s.returnCode}: " + args.take(12).joinToString(" ") + " ...\n" + err.takeLast(1500))
            val low = err.lowercase()
            val msg = when {
                "matches no streams" in err -> "в файле нет нужной дорожки (например, нет видео или нет звука)"
                "no such file" in low || "invalid data found" in low -> "файл не удалось открыть или он повреждён"
                "unknown encoder" in low || "encoder not found" in low -> "нужный кодировщик отсутствует в этой сборке ffmpeg"
                else -> err.trim().lines().lastOrNull { it.isNotBlank() } ?: "ffmpeg завершился с ошибкой ${s.returnCode}"
            }
            throw FfError(msg)
        }
    }

    fun uniqueFile(dir: File, name: String): File {
        var f = File(dir, name)
        if (!f.exists()) return f
        val base = name.substringBeforeLast('.', name); val ext = name.substringAfterLast('.', "")
        var i = 1
        while (true) {
            f = File(dir, if (ext.isEmpty()) "${base}_$i" else "${base}_$i.$ext")
            if (!f.exists()) return f
            i++
        }
    }

    fun stamp(): String = SimpleDateFormat("yyyy-MM-dd_HH-mm-ss", Locale.US).format(Date())

    // ---------------------------------------------------------------- время
    fun fmtTime(sec: Double): String {
        val s = maxOf(0.0, sec)
        val h = (s / 3600).toInt(); val m = ((s % 3600) / 60).toInt(); val r = s % 60
        return String.format(Locale.US, "%02d:%02d:%06.3f", h, m, r)
    }

    fun parseTime(text: String): Double {
        val t = text.trim().replace(",", ".")
        if (t.isEmpty()) throw IllegalArgumentException("Пустое время")
        val parts = t.split(":")
        if (parts.size > 3) throw IllegalArgumentException("Неверное время: $text")
        var sec = 0.0
        for (p in parts) {
            val v = p.toDoubleOrNull() ?: throw IllegalArgumentException("Неверное время: $text")
            if (v < 0) throw IllegalArgumentException("Неверное время: $text")
            sec = sec * 60 + v
        }
        return sec
    }

    // ---------------------------------------------------------------- сведения о файле
    fun probe(path: String): Media {
        val mi = FFprobeKit.getMediaInformation(path).mediaInformation
            ?: throw FfError("не удалось прочитать файл (неизвестный формат или файл повреждён)")
        val dur = mi.duration?.toDoubleOrNull() ?: 0.0
        var hv = false; var ha = false; var w = 0; var h = 0; var fps = 30.0; var rate = 48000; var vc = ""
        for (st in mi.streams) {
            when (st.type) {
                "video" -> {
                    val attached = st.allProperties?.optJSONObject("disposition")?.optInt("attached_pic", 0) == 1
                    if (!hv && !attached) {
                        hv = true
                        w = (st.width ?: 0L).toInt(); h = (st.height ?: 0L).toInt()
                        vc = st.codec ?: ""
                        val fr = st.averageFrameRate ?: ""
                        val p = fr.split("/")
                        val num = p.getOrNull(0)?.toDoubleOrNull(); val den = p.getOrNull(1)?.toDoubleOrNull() ?: 1.0
                        if (num != null && den > 0) fps = num / den
                    }
                }
                "audio" -> if (!ha) { ha = true; rate = st.sampleRate?.toIntOrNull() ?: 48000 }
            }
        }
        if (!hv && !ha) throw FfError("в файле нет ни видео, ни звука")
        return Media(path, dur, hv, ha, w, h, if (fps in 1.0..240.0) fps else 30.0, rate, vc)
    }

    fun keyframes(path: String): List<Double> {
        val s = FFmpegKit.executeWithArguments(arrayOf("-hide_banner", "-skip_frame", "nokey", "-i", path, "-an",
            "-vf", "showinfo", "-f", "null", "-"))
        return Regex("pts_time:\\s*([0-9.]+)").findAll(s.output ?: "").mapNotNull { it.groupValues[1].toDoubleOrNull() }
            .toSortedSet().toList()
    }

    // ---------------------------------------------------------------- быстрые операции с фрагментами
    fun trimStart(m: Media, pos: Double) = listOf(Clip(m.path, pos, m.duration))
    fun trimEnd(m: Media, pos: Double) = listOf(Clip(m.path, 0.0, pos))
    fun cutMiddle(m: Media, a: Double, b: Double): List<Clip> {
        val out = ArrayList<Clip>()
        if (a > 0.001) out += Clip(m.path, 0.0, a)
        if (m.duration - b > 0.001) out += Clip(m.path, b, m.duration)
        return out
    }

    fun validate(clips: List<Clip>) {
        if (clips.isEmpty()) throw IllegalArgumentException("Список фрагментов пуст")
        clips.forEachIndexed { i, c ->
            if (c.end - c.start < 0.04) throw IllegalArgumentException("Фрагмент №${i + 1}: конец должен быть позже начала")
        }
    }

    private fun f3(v: Double) = String.format(Locale.US, "%.3f", v)

    // ---------------------------------------------------------------- редактор: сборка фрагментов в один файл
    fun exportClips(clips: List<Clip>, outDir: File, cfg: Cfg, copyMode: Boolean, audioOnly: Boolean,
                    probes: MutableMap<String, Media>, tmp: File, name: String? = null): File {
        validate(clips)
        outDir.mkdirs()
        val pr = clips.map { c -> probes.getOrPut(c.path) { probe(c.path) } }
        val anyVideo = pr.any { it.hasVideo } && !audioOnly
        if (anyVideo && !pr.all { it.hasVideo })
            throw IllegalArgumentException("В списке есть и видео, и чисто аудио файлы. Уберите аудио файлы или включите «Только звук».")
        if (!anyVideo && pr.none { it.hasAudio }) throw IllegalArgumentException("В выбранных фрагментах нет звука.")
        val base = name ?: "edit_${stamp()}"

        // ---- без перекодирования
        if (copyMode) {
            var ext = "." + (clips[0].path.substringAfterLast('.', "mkv"))
            if (!anyVideo && pr[0].hasVideo) ext = ".mka"
            val out = uniqueFile(outDir, base + ext)
            val parts = ArrayList<File>()
            val kfCache = HashMap<String, List<Double>>()
            try {
                clips.forEachIndexed { i, c ->
                    val part = File(tmp, "p%04d%s".format(i, ext))
                    var start = c.start
                    if (anyVideo) {
                        val kfs = kfCache.getOrPut(c.path) { keyframes(c.path) }
                        val nxt = kfs.firstOrNull { it >= start - 0.01 }
                        if (kfs.isNotEmpty() && (nxt == null || nxt >= c.end - 0.1))
                            throw IllegalArgumentException("Фрагмент №${i + 1} короче интервала между ключевыми кадрами. Выберите точную нарезку (с перекодированием).")
                        if (nxt != null) start = nxt + 0.002
                    }
                    val dur = c.end - start
                    val cmd = if (anyVideo)
                        listOf("-y", "-ss", f3(start), "-t", f3(dur), "-i", c.path, "-c", "copy", "-avoid_negative_ts", "make_zero", part.path)
                    else
                        listOf("-y", "-i", c.path, "-vn", "-ss", f3(start), "-t", f3(dur), "-c", "copy", "-avoid_negative_ts", "make_zero", part.path)
                    run(cmd)
                    parts += part
                }
                val list = File(tmp, "list.txt")
                list.writeText(parts.joinToString("\n") { "file '" + it.path.replace("'", "'\\''") + "'" } + "\n")
                try {
                    run(listOf("-y", "-f", "concat", "-safe", "0", "-i", list.path, "-c", "copy", out.path))
                } catch (e: FfError) {
                    out.delete()
                    throw FfError("${e.message}. Для разных форматов исходников выберите точную нарезку.")
                }
            } finally { parts.forEach { it.delete() } }
            return out
        }

        // ---- с перекодированием (concat через filter_complex)
        val inputs = ArrayList<String>(); val chains = ArrayList<String>(); val labels = StringBuilder()
        val container: String; val afmt: String; val arate: Int
        var W = 0; var H = 0; var fps = 30
        if (anyVideo) {
            val first = pr.first { it.hasVideo }
            val res = RESOLUTIONS[cfg.res]
            W = res?.first ?: maxOf(2, first.width / 2 * 2); H = res?.second ?: maxOf(2, first.height / 2 * 2)
            fps = Math.round(first.fps).toInt().coerceIn(1, 120)
            container = cfg.container; afmt = audioFmtForVideo(container, cfg.fmt); arate = 48000
        } else {
            container = ""; afmt = resolveAudio(cfg.fmt)
            val r0 = if (pr[0].rate > 0) pr[0].rate else 48000
            arate = if (afmt in LIMITED_RATE) (if (r0 in listOf(32000, 44100, 48000)) r0 else 48000) else r0
        }
        clips.forEachIndexed { i, c ->
            val p = pr[i]; val dur = c.end - c.start
            inputs += listOf("-ss", f3(c.start), "-t", f3(dur), "-i", c.path)
            if (anyVideo) chains += "[$i:v:0]${fitFilter(W, H)},fps=$fps,setpts=PTS-STARTPTS[v$i]"
            chains += if (p.hasAudio) "[$i:a:0]aresample=$arate,aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS[a$i]"
            else "anullsrc=r=$arate:cl=stereo,atrim=duration=${f3(dur)},asetpts=PTS-STARTPTS[a$i]"
            labels.append(if (anyVideo) "[v$i][a$i]" else "[a$i]")
        }
        val concat = "$labels" + "concat=n=${clips.size}:v=${if (anyVideo) 1 else 0}:a=1" + (if (anyVideo) "[outv][outa]" else "[outa]")
        val fc = (chains + concat).joinToString(";")
        val out: File
        val cmd = ArrayList<String>(); cmd += "-y"; cmd += inputs; cmd += listOf("-filter_complex", fc)
        if (anyVideo) {
            out = uniqueFile(outDir, "$base.$container")
            cmd += listOf("-map", "[outv]", "-map", "[outa]")
            cmd += videoArgs(cfg.vcodec, cfg.crf, cfg.vpreset.ifBlank { "medium" }, container)
            cmd += audioArgs(afmt, cfg.abr, cfg.bits)
        } else {
            out = uniqueFile(outDir, base + AUDIO_FORMATS[afmt])
            cmd += listOf("-map", "[outa]"); cmd += audioArgs(afmt, cfg.abr, cfg.bits)
        }
        cmd += out.path
        try { run(cmd) } catch (e: Exception) { out.delete(); throw e }
        return out
    }

    // ---------------------------------------------------------------- конвертер
    fun convertFile(src: File, outDir: File, videoMode: Boolean, cfg: Cfg, rate: Int?): File {
        outDir.mkdirs()
        val stem = src.nameWithoutExtension
        val mid = ArrayList<String>(); val ext: String
        if (!videoMode) {
            ext = AUDIO_FORMATS[resolveAudio(cfg.fmt)]!!
            mid += listOf("-vn", "-sn", "-map", "0:a:0"); mid += audioArgs(cfg.fmt, cfg.abr, cfg.bits, rate)
        } else {
            val container = cfg.container
            ext = ".$container"
            mid += listOf("-map", "0:v:0", "-map", "0:a:0?", "-sn", "-vf", scaleFilter(cfg.res))
            mid += videoArgs(cfg.vcodec, cfg.crf, "medium", container)
            mid += audioArgs(audioFmtForVideo(container, cfg.fmt), cfg.abr, cfg.bits, rate)
        }
        val out = uniqueFile(outDir, stem + ext)
        try { run(listOf("-y", "-i", src.path) + mid + out.path) } catch (e: Exception) { out.delete(); throw e }
        return out
    }

    // ---------------------------------------------------------------- финализация записей
    fun finishAudio(wav: File, cfg: Cfg, outDir: File, base: String): File {
        val fmt = resolveAudio(cfg.fmt)
        val out = uniqueFile(outDir, base + AUDIO_FORMATS[fmt])
        try { run(listOf("-y", "-i", wav.path) + audioArgs(fmt, cfg.abr, cfg.bits) + out.path) }
        catch (e: Exception) { out.delete(); throw e }
        return out
    }

    private fun cropFilter(m: Media, c: Crop): String {
        val w = maxOf(16, ((m.width * c.w).toInt()) / 2 * 2).coerceAtMost(m.width / 2 * 2)
        val h = maxOf(16, ((m.height * c.h).toInt()) / 2 * 2).coerceAtMost(m.height / 2 * 2)
        val x = ((m.width * c.x).toInt() / 2 * 2).coerceIn(0, maxOf(0, m.width - w))
        val y = ((m.height * c.y).toInt() / 2 * 2).coerceIn(0, maxOf(0, m.height - h))
        return "crop=$w:$h:$x:$y"
    }

    /** Видео (временный H.264/H.265 в MP4) [+ звук WAV] -> нужный контейнер и кодеки. */
    fun finishVideo(video: File, wav: File?, cfg: Cfg, crop: Crop?, offsetMs: Double, outDir: File, base: String, bits: Int): File {
        val m = probe(video.path)
        val src = if (m.vcodec == "hevc") "h265" else m.vcodec
        val container = cfg.container
        val codec = resolveVideo(cfg.vcodec, container)
        val encode = crop != null || codec != src
        val cmd = ArrayList<String>(); cmd += "-y"
        val off = offsetMs / 1000.0
        if (wav == null) cmd += listOf("-i", video.path)
        else if (off >= 0) cmd += listOf("-i", video.path, "-itsoffset", String.format(Locale.US, "%.3f", off), "-i", wav.path)
        else cmd += listOf("-itsoffset", String.format(Locale.US, "%.3f", -off), "-i", video.path, "-i", wav.path)
        cmd += listOf("-map", "0:v:0"); if (wav != null) cmd += listOf("-map", "1:a:0")
        if (!encode) {
            cmd += listOf("-c:v", "copy")
            if (container == "avi") cmd += listOf("-bsf:v", if (src == "h265") "hevc_mp4toannexb" else "h264_mp4toannexb")
            if (src == "h265" && (container == "mp4" || container == "mov")) cmd += listOf("-tag:v", "hvc1")
        } else {
            val vf = ArrayList<String>()
            if (crop != null) vf += cropFilter(m, crop)
            vf += "scale=trunc(iw/2)*2:trunc(ih/2)*2,setsar=1"
            cmd += listOf("-vf", vf.joinToString(","))
            cmd += videoArgs(cfg.vcodec, cfg.crf, cfg.vpreset.ifBlank { "veryfast" }, container)
        }
        if (wav != null) cmd += audioArgs(audioFmtForVideo(container, cfg.fmt), cfg.abr, bits) else cmd += "-an"
        val out = uniqueFile(outDir, "$base.$container")
        cmd += out.path
        try { run(cmd) } catch (e: Exception) { out.delete(); throw e }
        return out
    }
}
