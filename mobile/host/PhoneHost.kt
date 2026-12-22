package com.osmium.osmium_mobile

import android.Manifest
import android.app.Activity
import android.app.AlertDialog
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.graphics.Point
import android.graphics.SurfaceTexture
import android.graphics.drawable.Icon
import android.hardware.display.DisplayManager
import android.hardware.display.VirtualDisplay
import android.media.MediaCodec
import android.media.MediaCodecInfo
import android.media.MediaFormat
import android.media.projection.MediaProjection
import android.media.projection.MediaProjectionConfig
import android.media.projection.MediaProjectionManager
import android.net.Uri
import android.opengl.EGL14
import android.opengl.EGLConfig
import android.opengl.EGLContext
import android.opengl.EGLDisplay
import android.opengl.EGLExt
import android.opengl.EGLSurface
import android.opengl.GLES11Ext
import android.opengl.GLES20
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.HandlerThread
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager
import android.os.SystemClock
import android.provider.Settings
import android.util.Log
import android.view.Display
import android.view.Surface
import androidx.annotation.Keep
import androidx.core.app.ServiceCompat
import io.flutter.plugin.common.BinaryMessenger
import io.flutter.plugin.common.MethodChannel
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.math.max

private const val TAG = "DeskviaHost"

/** Lets this phone be controlled: the screen permission, the session notification and the bridge to DeskviaHost.cpp. */
@Keep
object PhoneHost {
    private const val CAPTURE_REQUEST = 7301
    private const val PERMISSION_REQUEST = 7302
    private const val APPROVAL_TIMEOUT_MS = 40_000L

    private val main = Handler(Looper.getMainLooper())
    private var activity: Activity? = null
    private var channel: MethodChannel? = null
    private var pendingStart: MethodChannel.Result? = null
    private var approval: Approval? = null
    private var wakeLock: PowerManager.WakeLock? = null
    @Volatile private var video: ScreenVideo? = null
    internal var controller: String? = null
        private set
    internal var pendingApproval: String? = null
        private set

    private class Approval(val result: MethodChannel.Result, val dialog: AlertDialog?, val timeout: Runnable)

    // --- Called by the app -------------------------------------------------------------------------------

    fun attach(host: Activity, messenger: BinaryMessenger) {
        System.loadLibrary("osmium_mobile_engine")
        nativeInit()
        activity = host
        channel = MethodChannel(messenger, "com.xydragon.deskvia/host").also {
            it.setMethodCallHandler { call, result ->
                when (call.method) {
                    "start" -> start(result)
                    "stop" -> { stop(); result.success(null) }
                    "inputEnabled" -> result.success(RemoteInputService.connected)
                    "openInputSettings" -> result.success(open(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)))
                    "openAppSettings" -> result.success(open(Intent(
                        Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", host.packageName, null))))
                    "approve" -> askApproval(call.argument<String>("name").orEmpty(), result)
                    "cancelApproval" -> { answer(false); result.success(null) }
                    "session" -> { setController(call.argument<String>("name")); result.success(null) }
                    else -> result.notImplemented()
                }
            }
        }
    }

    fun detach(host: Activity) {
        if (activity !== host) return
        stop()
        channel?.setMethodCallHandler(null)
        channel = null
        activity = null
    }

    fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?): Boolean {
        if (requestCode != CAPTURE_REQUEST) return false
        val host = activity
        if (resultCode != Activity.RESULT_OK || data == null || host == null) {
            started(false)
            return true
        }
        try {
            host.startForegroundService(Intent(host, PhoneHostService::class.java)
                .putExtra(PhoneHostService.CONSENT, data))
        } catch (error: RuntimeException) {
            Log.w(TAG, "Unable to start the host service", error)
            started(false)
        }
        return true
    }

    private fun open(intent: Intent): Boolean = try {
        activity?.startActivity(intent)
        activity != null
    } catch (_: ActivityNotFoundException) {
        false
    }

    private fun start(result: MethodChannel.Result) {
        val host = activity
        if (host == null || pendingStart != null) return result.success(false)
        if (video != null) return result.success(true)
        // Needed for the request that asks whether somebody may connect while the app is in the background.
        if (Build.VERSION.SDK_INT >= 33 &&
            host.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            host.requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), PERMISSION_REQUEST)
        }
        val manager = host.getSystemService(MediaProjectionManager::class.java)
        val intent = if (Build.VERSION.SDK_INT >= 34) {
            manager.createScreenCaptureIntent(MediaProjectionConfig.createConfigForDefaultDisplay())
        } else {
            manager.createScreenCaptureIntent()
        }
        pendingStart = result
        try {
            @Suppress("DEPRECATION")
            host.startActivityForResult(intent, CAPTURE_REQUEST)
        } catch (_: ActivityNotFoundException) {
            started(false)
        }
    }

    internal fun started(ok: Boolean) {
        pendingStart?.success(ok)
        pendingStart = null
    }

    internal fun capture(service: Service, consent: Intent): Boolean {
        val projection = try {
            service.getSystemService(MediaProjectionManager::class.java)
                .getMediaProjection(Activity.RESULT_OK, consent)
        } catch (error: RuntimeException) {
            Log.w(TAG, "Screen capture refused", error)
            null
        } ?: return false
        return try {
            video = ScreenVideo(service.applicationContext, projection) { main.post { stop() } }
            true
        } catch (error: RuntimeException) {
            Log.w(TAG, "Screen capture unavailable", error)
            projection.stop()
            false
        }
    }

    /** Ends everything; also runs when Android withdraws the screen permission. */
    fun stop() {
        val active = video
        video = null
        answer(false)
        setController(null)
        started(false)
        active?.close()
        PhoneHostService.instance?.stopSelf()
        if (active != null) channel?.invokeMethod("stopped", null)
    }

    internal fun requestDisconnect() {
        channel?.invokeMethod("disconnect", null)
    }

    private fun setController(name: String?) {
        if (controller == name) return
        controller = name
        // Keep the screen on, and wake it, while somebody is working on it.
        wakeLock?.let { if (it.isHeld) it.release() }
        wakeLock = null
        if (name != null) {
            @Suppress("DEPRECATION")
            val flags = PowerManager.SCREEN_BRIGHT_WAKE_LOCK or PowerManager.ACQUIRE_CAUSES_WAKEUP
            wakeLock = activity?.getSystemService(PowerManager::class.java)?.newWakeLock(flags, "Deskvia:Host")
                ?.apply { setReferenceCounted(false); acquire() }
        }
        PhoneHostService.instance?.updateNotification()
    }

    private fun askApproval(name: String, result: MethodChannel.Result) {
        val host = activity
        if (host == null || approval != null) return result.success(false)
        pendingApproval = name
        val dialog = if (host.hasWindowFocus()) {
            AlertDialog.Builder(host)
                .setTitle(R.string.host_request_title)
                .setMessage(host.getString(R.string.host_request_message, name))
                .setPositiveButton(R.string.host_allow) { _, _ -> answer(true) }
                .setNegativeButton(R.string.host_decline) { _, _ -> answer(false) }
                .setCancelable(false)
                .show()
        } else {
            null
        }
        val timeout = Runnable { answer(false) }
        approval = Approval(result, dialog, timeout)
        main.postDelayed(timeout, APPROVAL_TIMEOUT_MS)
        if (dialog == null) PhoneHostService.instance?.showRequest(name)
    }

    internal fun answer(allowed: Boolean) {
        val request = approval ?: return
        approval = null
        pendingApproval = null
        main.removeCallbacks(request.timeout)
        request.dialog?.dismiss()
        PhoneHostService.instance?.hideRequest()
        request.result.success(allowed)
    }

    // --- Called by DeskviaHost.cpp on its own threads; signatures are looked up in nativeInit ------------

    /** Current screen size as width shl 32 or height; 0 once the screen can no longer be captured. */
    @JvmStatic
    fun screenSize(): Long = video?.screenSize() ?: 0

    @JvmStatic
    fun startVideo(width: Int, height: Int, fps: Int, bitrateKbps: Int): Boolean =
        video?.start(width, height, fps, bitrateKbps) == true

    @JvmStatic
    fun stopVideo() {
        video?.stop()
    }

    @JvmStatic
    fun requestKeyFrame() {
        video?.requestKeyFrame()
    }

    @JvmStatic
    fun onInput(kind: Int, a: Int, b: Int, x: Float, y: Float) = RemoteInputService.input(kind, a, b, x, y)

    @JvmStatic
    fun onText(utf8: ByteArray) = RemoteInputService.text(String(utf8, Charsets.UTF_8))

    @JvmStatic
    private external fun nativeInit()

    @JvmStatic
    external fun nativeFrame(buffer: ByteBuffer, offset: Int, size: Int, key: Boolean, width: Int, height: Int)
}

/** Holds the screen permission and shows, for as long as it lasts, that this phone can be controlled. */
class PhoneHostService : Service() {
    companion object {
        const val CONSENT = "consent"
        private const val ACTION_STOP = "com.xydragon.deskvia.HOST_STOP"
        private const val ACTION_DISCONNECT = "com.xydragon.deskvia.HOST_DISCONNECT"
        private const val ACTION_ALLOW = "com.xydragon.deskvia.HOST_ALLOW"
        private const val ACTION_DECLINE = "com.xydragon.deskvia.HOST_DECLINE"
        private const val STATUS_CHANNEL = "deskvia_host"
        private const val REQUEST_CHANNEL = "deskvia_host_request"
        private const val STATUS_ID = 1843
        private const val REQUEST_ID = 1844
        internal var instance: PhoneHostService? = null
            private set
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_STOP -> PhoneHost.stop()
            ACTION_DISCONNECT -> PhoneHost.requestDisconnect()
            ACTION_ALLOW -> PhoneHost.answer(true)
            ACTION_DECLINE -> PhoneHost.answer(false)
            else -> begin(intent)
        }
        return START_NOT_STICKY
    }

    private fun begin(intent: Intent?) {
        instance = this
        val manager = getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(NotificationChannel(
            STATUS_CHANNEL, getString(R.string.host_channel), NotificationManager.IMPORTANCE_LOW))
        manager.createNotificationChannel(NotificationChannel(
            REQUEST_CHANNEL, getString(R.string.host_request_channel), NotificationManager.IMPORTANCE_HIGH))
        @Suppress("DEPRECATION")
        val consent = intent?.getParcelableExtra<Intent>(CONSENT)
        val ok = try {
            val type = if (Build.VERSION.SDK_INT >= 29) ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION else 0
            ServiceCompat.startForeground(this, STATUS_ID, statusNotification(), type)
            consent != null && PhoneHost.capture(this, consent)
        } catch (error: RuntimeException) {
            Log.w(TAG, "Unable to enter the foreground", error)
            false
        }
        PhoneHost.started(ok)
        if (!ok) stopSelf()
    }

    fun updateNotification() {
        getSystemService(NotificationManager::class.java).notify(STATUS_ID, statusNotification())
    }

    private fun action(name: String, label: Int, unlock: Boolean = false): Notification.Action {
        val intent = PendingIntent.getService(
            this, 0, Intent(this, PhoneHostService::class.java).setAction(name), PendingIntent.FLAG_IMMUTABLE)
        return Notification.Action.Builder(null as Icon?, getString(label), intent)
            .apply { if (unlock && Build.VERSION.SDK_INT >= 31) setAuthenticationRequired(true) }
            .build()
    }

    private fun openApp(): PendingIntent = PendingIntent.getActivity(
        this, 0, Intent(this, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP), PendingIntent.FLAG_IMMUTABLE)

    private fun statusNotification(): Notification {
        val controller = PhoneHost.controller
        return Notification.Builder(this, STATUS_CHANNEL)
            .setSmallIcon(android.R.drawable.ic_menu_view)
            .setContentTitle("Deskvia")
            .setContentText(if (controller == null) getString(R.string.host_ready)
                            else getString(R.string.host_controlled, controller))
            .setContentIntent(openApp())
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .addAction(if (controller == null) action(ACTION_STOP, R.string.host_stop)
                       else action(ACTION_DISCONNECT, R.string.host_disconnect))
            .build()
    }

    fun showRequest(name: String) {
        getSystemService(NotificationManager::class.java).notify(REQUEST_ID,
            Notification.Builder(this, REQUEST_CHANNEL)
                .setSmallIcon(android.R.drawable.ic_menu_view)
                .setContentTitle(getString(R.string.host_request_title))
                .setContentText(getString(R.string.host_request_message, name))
                .setStyle(Notification.BigTextStyle().bigText(getString(R.string.host_request_message, name)))
                .setCategory(Notification.CATEGORY_CALL)
                .setAutoCancel(false)
                .setOngoing(true)
                // Allowing from the lock screen needs the phone's own unlock first.
                .addAction(action(ACTION_ALLOW, R.string.host_allow, unlock = true))
                .addAction(action(ACTION_DECLINE, R.string.host_decline))
                .build())
    }

    fun hideRequest() = getSystemService(NotificationManager::class.java).cancel(REQUEST_ID)

    override fun onDestroy() {
        hideRequest()
        if (instance === this) {
            instance = null
            PhoneHost.stop()
        }
        super.onDestroy()
    }
}

/**
 * Screen to H.264. The screen is mirrored into a GL texture and redrawn into the encoder, so a still screen
 * keeps producing frames and a key frame can be made at any time.
 */
private class ScreenVideo(
    private val context: Context,
    private val projection: MediaProjection,
    private val onLost: () -> Unit
) {
    private val drawThread = HandlerThread("deskvia-screen").apply { start() }
    private val draw = Handler(drawThread.looper)
    private val codecThread = HandlerThread("deskvia-encoder").apply { start() }
    private val codecHandler = Handler(codecThread.looper)
    private val screen: Display =
        context.getSystemService(DisplayManager::class.java).getDisplay(Display.DEFAULT_DISPLAY)
    private val callback = object : MediaProjection.Callback() {
        override fun onStop() = onLost()
    }
    private val mirror: VirtualDisplay

    @Volatile private var closed = false
    private var gl: Gl? = null
    private var encoder: Encoder? = null
    private var dirty = false
    private var keyWanted = false
    private var lastDraw = 0L

    init {
        projection.registerCallback(callback, draw)
        val size = Point().also { @Suppress("DEPRECATION") screen.getRealSize(it) }
        mirror = projection.createVirtualDisplay("Deskvia", size.x, size.y, density(),
            DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR, null, null, draw)
            ?: throw IllegalStateException("No virtual display")
    }

    private fun density() = max(1, context.resources.configuration.densityDpi)

    fun screenSize(): Long {
        if (closed) return 0
        val size = Point().also { @Suppress("DEPRECATION") screen.getRealSize(it) }
        return (size.x.toLong() shl 32) or size.y.toLong()
    }

    private fun <T> onDraw(fallback: T, block: () -> T): T {
        var value = fallback
        val done = CountDownLatch(1)
        val posted = draw.post {
            try {
                value = block()
            } catch (error: RuntimeException) {
                Log.w(TAG, "Screen video failed", error)
            } finally {
                done.countDown()
            }
        }
        if (posted) done.await(6, TimeUnit.SECONDS)
        return value
    }

    fun start(width: Int, height: Int, fps: Int, bitrateKbps: Int): Boolean = onDraw(false) {
        if (closed) return@onDraw false
        release()
        val pipeline = gl ?: Gl().also {
            gl = it
            it.texture.setOnFrameAvailableListener({ dirty = true }, draw)
        }
        // Some encoders refuse sizes they advertise; step down rather than fail.
        for (scale in listOf(8, 6, 4)) {
            val w = (width * scale / 8) and 7.inv()
            val h = (height * scale / 8) and 7.inv()
            val next = try {
                Encoder(w, h, fps, bitrateKbps, codecHandler)
            } catch (error: Exception) {
                Log.w(TAG, "Encoder refused ${w}x$h", error)
                continue
            }
            encoder = next
            pipeline.target(next.surface)
            pipeline.texture.setDefaultBufferSize(w, h)
            mirror.resize(w, h, density())
            mirror.surface = pipeline.input
            keyWanted = true
            draw.removeCallbacks(tick)
            draw.post(tick)
            return@onDraw true
        }
        false
    }

    private val tick = object : Runnable {
        override fun run() {
            val target = encoder ?: return
            val now = SystemClock.uptimeMillis()
            if (dirty || keyWanted || now - lastDraw >= 400) {
                if (keyWanted) target.requestKeyFrame()
                keyWanted = false
                gl?.draw(target.width, target.height, dirty)
                dirty = false
                lastDraw = now
            }
            draw.postAtTime(this, now + 1000L / target.fps)
        }
    }

    fun requestKeyFrame() {
        draw.post { keyWanted = true }
    }

    private fun release() {
        draw.removeCallbacks(tick)
        val old = encoder ?: return
        encoder = null
        mirror.surface = null
        gl?.target(null)
        old.release()
    }

    fun stop() {
        onDraw(Unit) { release() }
    }

    fun close() {
        if (closed) return
        closed = true
        onDraw(Unit) {
            release()
            projection.unregisterCallback(callback)
            mirror.release()
            projection.stop()
            gl?.release()
            gl = null
        }
        drawThread.quitSafely()
        codecThread.quitSafely()
    }

    private class Encoder(
        val width: Int, val height: Int, val fps: Int, bitrateKbps: Int, private val handler: Handler
    ) : MediaCodec.Callback() {
        private val codec = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_VIDEO_AVC)
        private var header = ByteArray(0)
        private var released = false
        val surface: Surface

        init {
            try {
                val format = MediaFormat.createVideoFormat(MediaFormat.MIMETYPE_VIDEO_AVC, width, height).apply {
                    setInteger(MediaFormat.KEY_COLOR_FORMAT, MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface)
                    setInteger(MediaFormat.KEY_BIT_RATE, bitrateKbps * 1000)
                    setInteger(MediaFormat.KEY_FRAME_RATE, fps)
                    setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, 5)
                    setInteger(MediaFormat.KEY_PRIORITY, 0)
                    setInteger(MediaFormat.KEY_COLOR_STANDARD, MediaFormat.COLOR_STANDARD_BT709)
                    setInteger(MediaFormat.KEY_COLOR_RANGE, MediaFormat.COLOR_RANGE_LIMITED)
                    setInteger(MediaFormat.KEY_COLOR_TRANSFER, MediaFormat.COLOR_TRANSFER_SDR_VIDEO)
                    if (Build.VERSION.SDK_INT >= 29) setInteger(MediaFormat.KEY_MAX_B_FRAMES, 0)
                }
                codec.setCallback(this, handler)
                codec.configure(format, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE)
                surface = codec.createInputSurface()
                codec.start()
            } catch (error: Exception) {
                codec.release()
                throw error
            }
        }

        fun requestKeyFrame() {
            try {
                codec.setParameters(Bundle().apply { putInt(MediaCodec.PARAMETER_KEY_REQUEST_SYNC_FRAME, 0) })
            } catch (_: IllegalStateException) {
                // The codec failed; onError reports it.
            }
        }

        // Runs on the callback thread, so no frame is being read while its buffer goes away.
        fun release() {
            val done = CountDownLatch(1)
            handler.post {
                released = true
                try {
                    codec.stop()
                } catch (_: IllegalStateException) {
                }
                codec.release()
                surface.release()
                done.countDown()
            }
            done.await(4, TimeUnit.SECONDS)
        }

        override fun onInputBufferAvailable(codec: MediaCodec, index: Int) = Unit

        override fun onOutputFormatChanged(codec: MediaCodec, format: MediaFormat) = Unit

        override fun onOutputBufferAvailable(codec: MediaCodec, index: Int, info: MediaCodec.BufferInfo) {
            if (released) return
            try {
                val data = codec.getOutputBuffer(index)
                if (data != null && info.size > 0) deliver(data, info)
                codec.releaseOutputBuffer(index, false)
            } catch (error: IllegalStateException) {
                Log.w(TAG, "Encoder output lost", error)
            }
        }

        private fun deliver(data: ByteBuffer, info: MediaCodec.BufferInfo) {
            data.position(info.offset).limit(info.offset + info.size)
            if (info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG != 0) {
                header = ByteArray(info.size).also { data.get(it) }
                return
            }
            val key = info.flags and MediaCodec.BUFFER_FLAG_KEY_FRAME != 0
            if (key && header.isNotEmpty()) {
                // Every key frame carries its own parameters: the viewer may join at any of them.
                val whole = ByteBuffer.allocateDirect(header.size + info.size)
                whole.put(header).put(data)
                PhoneHost.nativeFrame(whole, 0, whole.capacity(), true, width, height)
            } else {
                PhoneHost.nativeFrame(data, info.offset, info.size, key, width, height)
            }
        }

        override fun onError(codec: MediaCodec, error: MediaCodec.CodecException) {
            Log.w(TAG, "Encoder failed", error)
            if (!released) PhoneHost.stop()
        }
    }

    private class Gl {
        private val display: EGLDisplay = EGL14.eglGetDisplay(EGL14.EGL_DEFAULT_DISPLAY)
        private val config: EGLConfig
        private val context: EGLContext
        private val idle: EGLSurface
        private var output: EGLSurface = EGL14.EGL_NO_SURFACE
        private val program: Int
        private val textureId: Int
        private val transform = FloatArray(16)
        private val corners = ByteBuffer.allocateDirect(32).order(ByteOrder.nativeOrder()).asFloatBuffer()
            .apply { put(floatArrayOf(-1f, -1f, 1f, -1f, -1f, 1f, 1f, 1f)).position(0) }
        val texture: SurfaceTexture
        val input: Surface

        init {
            val version = IntArray(2)
            check(EGL14.eglInitialize(display, version, 0, version, 1)) { "EGL unavailable" }
            val configs = arrayOfNulls<EGLConfig>(1)
            val count = IntArray(1)
            EGL14.eglChooseConfig(display, intArrayOf(
                EGL14.EGL_RED_SIZE, 8, EGL14.EGL_GREEN_SIZE, 8, EGL14.EGL_BLUE_SIZE, 8, EGL14.EGL_ALPHA_SIZE, 8,
                EGL14.EGL_RENDERABLE_TYPE, EGL14.EGL_OPENGL_ES2_BIT,
                EGL14.EGL_SURFACE_TYPE, EGL14.EGL_WINDOW_BIT or EGL14.EGL_PBUFFER_BIT,
                EGLExt.EGL_RECORDABLE_ANDROID, 1, EGL14.EGL_NONE), 0, configs, 0, 1, count, 0)
            config = checkNotNull(configs[0]) { "No recordable EGL config" }
            context = EGL14.eglCreateContext(display, config, EGL14.EGL_NO_CONTEXT,
                intArrayOf(EGL14.EGL_CONTEXT_CLIENT_VERSION, 2, EGL14.EGL_NONE), 0)
            idle = EGL14.eglCreatePbufferSurface(display, config,
                intArrayOf(EGL14.EGL_WIDTH, 1, EGL14.EGL_HEIGHT, 1, EGL14.EGL_NONE), 0)
            check(EGL14.eglMakeCurrent(display, idle, idle, context)) { "EGL context unavailable" }
            program = GLES20.glCreateProgram()
            shader(GLES20.GL_VERTEX_SHADER, """
                attribute vec2 corner; uniform mat4 transform; varying vec2 at;
                void main() {
                    gl_Position = vec4(corner, 0.0, 1.0);
                    at = (transform * vec4(corner * 0.5 + 0.5, 0.0, 1.0)).xy;
                }""")
            shader(GLES20.GL_FRAGMENT_SHADER, """
                #extension GL_OES_EGL_image_external : require
                precision mediump float; varying highp vec2 at; uniform samplerExternalOES screen;
                void main() { gl_FragColor = texture2D(screen, at); }""")
            GLES20.glLinkProgram(program)
            val linked = IntArray(1)
            GLES20.glGetProgramiv(program, GLES20.GL_LINK_STATUS, linked, 0)
            check(linked[0] != 0) { "Shader: ${GLES20.glGetProgramInfoLog(program)}" }
            val ids = IntArray(1)
            GLES20.glGenTextures(1, ids, 0)
            textureId = ids[0]
            val kind = GLES11Ext.GL_TEXTURE_EXTERNAL_OES
            GLES20.glBindTexture(kind, textureId)
            GLES20.glTexParameteri(kind, GLES20.GL_TEXTURE_MIN_FILTER, GLES20.GL_LINEAR)
            GLES20.glTexParameteri(kind, GLES20.GL_TEXTURE_MAG_FILTER, GLES20.GL_LINEAR)
            GLES20.glTexParameteri(kind, GLES20.GL_TEXTURE_WRAP_S, GLES20.GL_CLAMP_TO_EDGE)
            GLES20.glTexParameteri(kind, GLES20.GL_TEXTURE_WRAP_T, GLES20.GL_CLAMP_TO_EDGE)
            texture = SurfaceTexture(textureId)
            input = Surface(texture)
        }

        private fun shader(type: Int, source: String) {
            val id = GLES20.glCreateShader(type)
            GLES20.glShaderSource(id, source.trimIndent())
            GLES20.glCompileShader(id)
            GLES20.glAttachShader(program, id)
        }

        fun target(surface: Surface?) {
            EGL14.eglMakeCurrent(display, idle, idle, context)
            if (output != EGL14.EGL_NO_SURFACE) EGL14.eglDestroySurface(display, output)
            output = if (surface == null) EGL14.EGL_NO_SURFACE else EGL14.eglCreateWindowSurface(
                display, config, surface, intArrayOf(EGL14.EGL_NONE), 0)
            if (surface != null) {
                check(EGL14.eglMakeCurrent(display, output, output, context)) { "Encoder surface unavailable" }
            }
        }

        fun draw(width: Int, height: Int, update: Boolean) {
            if (output == EGL14.EGL_NO_SURFACE) return
            if (update) texture.updateTexImage()
            texture.getTransformMatrix(transform)
            GLES20.glViewport(0, 0, width, height)
            GLES20.glClearColor(0f, 0f, 0f, 1f)
            GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT)
            GLES20.glUseProgram(program)
            GLES20.glBindTexture(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, textureId)
            GLES20.glUniformMatrix4fv(GLES20.glGetUniformLocation(program, "transform"), 1, false, transform, 0)
            val corner = GLES20.glGetAttribLocation(program, "corner")
            GLES20.glEnableVertexAttribArray(corner)
            GLES20.glVertexAttribPointer(corner, 2, GLES20.GL_FLOAT, false, 0, corners)
            GLES20.glDrawArrays(GLES20.GL_TRIANGLE_STRIP, 0, 4)
            EGLExt.eglPresentationTimeANDROID(display, output, System.nanoTime())
            EGL14.eglSwapBuffers(display, output)
        }

        fun release() {
            target(null)
            input.release()
            texture.release()
            EGL14.eglMakeCurrent(display, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_CONTEXT)
            EGL14.eglDestroySurface(display, idle)
            EGL14.eglDestroyContext(display, context)
            // The display is shared with Flutter; only this thread's use of it ends here.
            EGL14.eglReleaseThread()
        }
    }
}
