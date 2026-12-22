package com.osmium.osmium_mobile

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.AccessibilityServiceInfo
import android.accessibilityservice.GestureDescription
import android.accessibilityservice.GestureDescription.StrokeDescription
import android.graphics.Path
import android.graphics.Point
import android.hardware.display.DisplayManager
import android.media.AudioManager
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.view.Display
import android.view.KeyEvent
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import kotlin.math.abs
import kotlin.math.roundToInt

/** Turns the controller's mouse and keyboard into touches, navigation and text on this phone. */
class RemoteInputService : AccessibilityService() {
    companion object {
        // Must match InputKind in DeskviaHost.cpp.
        private const val MOVE = 1
        private const val BUTTON = 2
        private const val WHEEL = 3
        private const val KEY = 4
        private const val RELEASE_ALL = 5

        private val main = Handler(Looper.getMainLooper())
        @Volatile private var instance: RemoteInputService? = null
        val connected: Boolean get() = instance != null

        fun input(kind: Int, a: Int, b: Int, x: Float, y: Float) {
            main.post { instance?.handle(kind, a, b, x, y) }
        }

        fun text(value: String) {
            main.post { instance?.type(value) }
        }
    }

    // One finger. Android accepts a held touch only as a chain of short strokes, each starting where the last
    // one ended, so new positions wait until the running stroke has finished.
    private var stroke: StrokeDescription? = null
    private var running = false
    private var held = false
    private var at = Point()
    private var wanted = Point()
    private var next: Point? = null
    private var released: Point? = null
    private var generation = 0
    private var wheel = 0
    private var wheelRunning = false
    private var capsLock = false
    private val keys = mutableSetOf<Int>()

    override fun onServiceConnected() {
        super.onServiceConnected()
        if (Build.VERSION.SDK_INT >= 33) {
            serviceInfo = serviceInfo.apply { flags = flags or AccessibilityServiceInfo.FLAG_INPUT_METHOD_EDITOR }
        }
        instance = this
    }

    override fun onDestroy() {
        if (instance === this) instance = null
        super.onDestroy()
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) = Unit

    override fun onInterrupt() = Unit

    private fun handle(kind: Int, a: Int, b: Int, x: Float, y: Float) {
        val screen = Point()
        @Suppress("DEPRECATION")
        getSystemService(DisplayManager::class.java).getDisplay(Display.DEFAULT_DISPLAY).getRealSize(screen)
        val point = Point((x * screen.x).roundToInt().coerceIn(0, screen.x - 1),
            (y * screen.y).roundToInt().coerceIn(0, screen.y - 1))
        when (kind) {
            MOVE -> if (held) { wanted = point; advance() }
            BUTTON -> button(a, b != 0, point)
            WHEEL -> scroll(b, point, screen)
            KEY -> key(a, b != 0)
            RELEASE_ALL -> {
                keys.clear()
                next = null
                if (held) { held = false; advance() }
            }
        }
    }

    // --- Pointer -----------------------------------------------------------------------------------------

    private fun button(index: Int, down: Boolean, point: Point) {
        when (index) {
            0 -> when {
                down -> if (!held) press(point)
                next != null -> released = point
                held -> { wanted = point; held = false; advance() }
            }
            1 -> if (down) performGlobalAction(GLOBAL_ACTION_HOME)
            2, 3 -> if (down) performGlobalAction(GLOBAL_ACTION_BACK)
            4 -> if (down) performGlobalAction(GLOBAL_ACTION_RECENTS)
        }
    }

    private fun press(point: Point) {
        // A second click can arrive while the first one is still being lifted; it starts when that has ended.
        if (stroke != null) {
            next = point
            released = null
            return
        }
        held = true
        at = point
        wanted = point
        send(StrokeDescription(path(point, point), 0, 10, true))
    }

    private fun path(from: Point, to: Point) = Path().apply {
        moveTo(from.x.toFloat(), from.y.toFloat())
        if (from != to) lineTo(to.x.toFloat(), to.y.toFloat())
    }

    private fun advance() {
        val previous = stroke
        if (running || previous == null) return
        if (held && at == wanted) return
        val target = Point(wanted)
        send(previous.continueStroke(path(at, target), 0, 16, held))
        at = target
    }

    private fun send(next: StrokeDescription) {
        val ends = !next.willContinue()
        stroke = next
        running = true
        val own = ++generation
        val sent = dispatchGesture(GestureDescription.Builder().addStroke(next).build(),
            object : GestureResultCallback() {
                override fun onCompleted(gesture: GestureDescription?) {
                    if (own != generation) return
                    running = false
                    if (ends) follow() else advance()
                }

                override fun onCancelled(gesture: GestureDescription?) {
                    if (own == generation) reset()
                }
            }, main)
        if (!sent) reset()
    }

    private fun follow() {
        stroke = null
        val point = next ?: return
        next = null
        press(point)
        released?.let { wanted = it; held = false }
    }

    private fun reset() {
        next = null
        running = false
        held = false
        stroke = null
    }

    private fun scroll(delta: Int, point: Point, screen: Point) {
        if (delta == 0 || held) return
        wheel += delta
        if (wheelRunning || abs(wheel) < 30) return
        // Wheel up shows what is above, which on a phone is a finger moving down.
        val distance = (wheel / 120f * screen.y / 7f).roundToInt().coerceIn(-screen.y / 2, screen.y / 2)
        wheel = 0
        // Stay clear of the system gesture areas at the edges.
        val top = screen.y / 10
        val bottom = screen.y - screen.y / 10
        val end = (point.y + distance).coerceIn(top, bottom)
        val start = (end - distance).coerceIn(top, bottom)
        if (start == end) return
        val from = Point(point.x.coerceIn(screen.x / 12, screen.x - screen.x / 12), start)
        wheelRunning = true
        val done = object : GestureResultCallback() {
            private fun finish() {
                wheelRunning = false
                if (abs(wheel) >= 30) scroll(wheel.also { wheel = 0 }, point, screen)
            }
            override fun onCompleted(gesture: GestureDescription?) = finish()
            override fun onCancelled(gesture: GestureDescription?) = finish()
        }
        val swipe = StrokeDescription(path(from, Point(from.x, end)), 0, 90)
        if (!dispatchGesture(GestureDescription.Builder().addStroke(swipe).build(), done, main)) wheelRunning = false
    }

    // --- Keyboard; vk is a Windows virtual key code ------------------------------------------------------

    private fun down(vararg codes: Int) = codes.any { it in keys }
    private val shift get() = down(0x10, 0xA0, 0xA1)
    private val ctrl get() = down(0x11, 0xA2, 0xA3)
    private val alt get() = down(0x12, 0xA4, 0xA5)

    private fun key(vk: Int, pressed: Boolean) {
        if (!pressed) {
            keys.remove(vk)
            return
        }
        val first = keys.add(vk)
        when (vk) {
            0x14 -> if (first) capsLock = !capsLock
            0x1B, 0xA6 -> if (first) performGlobalAction(GLOBAL_ACTION_BACK)
            0x5B, 0x5C, 0xAC -> if (first) performGlobalAction(GLOBAL_ACTION_HOME)
            0xAD, 0xAE, 0xAF -> getSystemService(AudioManager::class.java)?.adjustSuggestedStreamVolume(
                when (vk) { 0xAD -> AudioManager.ADJUST_TOGGLE_MUTE; 0xAE -> AudioManager.ADJUST_LOWER
                            else -> AudioManager.ADJUST_RAISE },
                AudioManager.USE_DEFAULT_STREAM_TYPE, AudioManager.FLAG_SHOW_UI)
            0x09 -> if (alt) performGlobalAction(GLOBAL_ACTION_RECENTS) else edit(KeyEvent.KEYCODE_TAB)
            0x08 -> edit(KeyEvent.KEYCODE_DEL)
            0x2E -> edit(KeyEvent.KEYCODE_FORWARD_DEL)
            0x0D -> edit(KeyEvent.KEYCODE_ENTER)
            0x21 -> edit(KeyEvent.KEYCODE_PAGE_UP)
            0x22 -> edit(KeyEvent.KEYCODE_PAGE_DOWN)
            0x23 -> edit(KeyEvent.KEYCODE_MOVE_END)
            0x24 -> edit(KeyEvent.KEYCODE_MOVE_HOME)
            0x25 -> edit(KeyEvent.KEYCODE_DPAD_LEFT)
            0x26 -> edit(KeyEvent.KEYCODE_DPAD_UP)
            0x27 -> edit(KeyEvent.KEYCODE_DPAD_RIGHT)
            0x28 -> edit(KeyEvent.KEYCODE_DPAD_DOWN)
            else -> {
                if (alt) return
                if (ctrl) return shortcut(vk)
                character(vk)?.let { type(it.toString()) }
            }
        }
    }

    /** US keyboard layout, which is what key codes without text describe. */
    private fun character(vk: Int): Char? = when (vk) {
        0x20 -> ' '
        in 0x41..0x5A -> if (shift != capsLock) vk.toChar() else vk.toChar().lowercaseChar()
        in 0x30..0x39 -> if (shift) ")!@#$%^&*("[vk - 0x30] else vk.toChar()
        in 0x60..0x69 -> '0' + (vk - 0x60)
        0x6A -> '*'
        0x6B -> '+'
        0x6D -> '-'
        0x6E -> '.'
        0x6F -> '/'
        0xBA -> if (shift) ':' else ';'
        0xBB -> if (shift) '+' else '='
        0xBC -> if (shift) '<' else ','
        0xBD -> if (shift) '_' else '-'
        0xBE -> if (shift) '>' else '.'
        0xBF -> if (shift) '?' else '/'
        0xC0 -> if (shift) '~' else '`'
        0xDB -> if (shift) '{' else '['
        0xDC -> if (shift) '|' else '\\'
        0xDD -> if (shift) '}' else ']'
        0xDE -> if (shift) '"' else '\''
        else -> null
    }

    private fun shortcut(vk: Int) {
        val node = focused()
        val editor = if (Build.VERSION.SDK_INT >= 33) inputMethod?.currentInputConnection else null
        when (vk) {
            0x41 -> if (editor != null) editor.performContextMenuAction(android.R.id.selectAll) else node?.let {
                select(it, 0, contents(it).length)
            }
            0x43 -> if (editor != null) editor.performContextMenuAction(android.R.id.copy)
                    else node?.performAction(AccessibilityNodeInfo.ACTION_COPY)
            0x56 -> if (editor != null) editor.performContextMenuAction(android.R.id.paste)
                    else node?.performAction(AccessibilityNodeInfo.ACTION_PASTE)
            0x58 -> if (editor != null) editor.performContextMenuAction(android.R.id.cut)
                    else node?.performAction(AccessibilityNodeInfo.ACTION_CUT)
        }
    }

    private fun focused(): AccessibilityNodeInfo? =
        findFocus(AccessibilityNodeInfo.FOCUS_INPUT)?.takeIf { it.isEditable }

    private fun contents(node: AccessibilityNodeInfo): String =
        if (node.isShowingHintText) "" else node.text?.toString().orEmpty()

    private fun select(node: AccessibilityNodeInfo, start: Int, end: Int) {
        node.performAction(AccessibilityNodeInfo.ACTION_SET_SELECTION, Bundle().apply {
            putInt(AccessibilityNodeInfo.ACTION_ARGUMENT_SELECTION_START_INT, start)
            putInt(AccessibilityNodeInfo.ACTION_ARGUMENT_SELECTION_END_INT, end)
        })
    }

    private fun type(value: String) {
        if (Build.VERSION.SDK_INT >= 33) {
            inputMethod?.currentInputConnection?.let {
                it.commitText(value, 1, null)
                return
            }
        }
        focused()?.let { node -> replace(node) { text, start, end -> Triple(start, end, value) } }
    }

    private fun edit(code: Int) {
        if (Build.VERSION.SDK_INT >= 33) {
            inputMethod?.currentInputConnection?.let {
                val now = SystemClock.uptimeMillis()
                val meta = (if (shift) KeyEvent.META_SHIFT_ON or KeyEvent.META_SHIFT_LEFT_ON else 0) or
                    (if (ctrl) KeyEvent.META_CTRL_ON or KeyEvent.META_CTRL_LEFT_ON else 0)
                it.sendKeyEvent(KeyEvent(now, now, KeyEvent.ACTION_DOWN, code, 0, meta))
                it.sendKeyEvent(KeyEvent(now, now, KeyEvent.ACTION_UP, code, 0, meta))
                return
            }
        }
        // Before Android 13 a service can only rewrite the field.
        val node = focused() ?: return
        val length = contents(node).length
        val caret = node.textSelectionEnd.takeIf { it in 0..length } ?: length
        when (code) {
            KeyEvent.KEYCODE_DEL -> replace(node) { text, start, end ->
                if (start != end) Triple(start, end, "")
                else Triple(if (start > 0) text.offsetByCodePoints(start, -1) else 0, end, "")
            }
            KeyEvent.KEYCODE_FORWARD_DEL -> replace(node) { text, start, end ->
                if (start != end) Triple(start, end, "")
                else Triple(start, if (end < text.length) text.offsetByCodePoints(end, 1) else end, "")
            }
            KeyEvent.KEYCODE_ENTER -> {
                val sent = Build.VERSION.SDK_INT >= 30 && !node.isMultiLine &&
                    node.performAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_IME_ENTER.id)
                if (!sent && node.isMultiLine) replace(node) { _, start, end -> Triple(start, end, "\n") }
            }
            KeyEvent.KEYCODE_DPAD_LEFT -> (caret - 1).coerceAtLeast(0).let { select(node, it, it) }
            KeyEvent.KEYCODE_DPAD_RIGHT -> (caret + 1).coerceAtMost(length).let { select(node, it, it) }
            KeyEvent.KEYCODE_MOVE_HOME -> select(node, 0, 0)
            KeyEvent.KEYCODE_MOVE_END -> select(node, length, length)
        }
    }

    /** [change] names the range to replace and its replacement, given the text and the current selection. */
    private fun replace(node: AccessibilityNodeInfo, change: (String, Int, Int) -> Triple<Int, Int, String>) {
        val text = contents(node)
        val a = node.textSelectionStart.takeIf { it in 0..text.length } ?: text.length
        val b = node.textSelectionEnd.takeIf { it in 0..text.length } ?: text.length
        val (start, end, value) = change(text, minOf(a, b), maxOf(a, b))
        val done = node.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, Bundle().apply {
            putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE,
                text.replaceRange(start, end, value))
        })
        if (done) {
            val caret = start + value.length
            node.refresh()
            select(node, caret, caret)
        }
    }
}
