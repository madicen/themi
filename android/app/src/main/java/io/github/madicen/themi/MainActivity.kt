package io.github.madicen.themi

import android.Manifest
import android.annotation.SuppressLint
import android.app.AlertDialog
import android.content.ActivityNotFoundException
import android.content.ComponentName
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.net.ConnectivityManager
import android.net.Network
import android.net.Uri
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup
import android.view.WindowManager
import android.view.inputmethod.EditorInfo
import android.webkit.CookieManager
import android.webkit.PermissionRequest
import android.webkit.RenderProcessGoneDetail
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.EditText
import android.widget.TextView
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.net.toUri
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.core.view.isVisible
import androidx.core.view.updatePadding
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import kotlin.concurrent.thread

/**
 * The wall, full screen, all day. Everything a person reads or decides is a page Themi draws;
 * the app's own words are for its address, its menu, and when Themi can't be reached.
 */
class MainActivity : ComponentActivity() {
    private lateinit var kept: Kept
    private lateinit var unreachable: TextView
    private lateinit var address: View
    private var web: WebView? = null
    private val later = Handler(Looper.getMainLooper())
    private val retries = Retries()
    private val corner = Corner()
    private var failed = false // the page being loaded didn't come
    private var asking: PermissionRequest? = null
    private var choosing: ValueCallback<Array<Uri>>? = null

    private val microphone = registerForActivityResult(ActivityResultContracts.RequestPermission()) { given ->
        asking?.let { if (given) it.grant(arrayOf(Microphone.AUDIO)) else it.deny() }
        asking = null
    }
    private val files = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        choosing?.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result.resultCode, result.data))
        choosing = null
    }
    private val networks = object : ConnectivityManager.NetworkCallback() {
        override fun onAvailable(network: Network) {
            later.post {
                if (unreachable.isVisible) {
                    retries.reset()
                    open()
                }
            }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        kept = Kept(this)
        WindowCompat.setDecorFitsSystemWindows(window, false)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        setContentView(R.layout.main)
        // The bars are drawn over; the keyboard isn't: the page gets the room above it.
        ViewCompat.setOnApplyWindowInsetsListener(findViewById(R.id.root)) { root, insets ->
            root.updatePadding(bottom = insets.getInsets(WindowInsetsCompat.Type.ime()).bottom)
            WindowInsetsCompat.CONSUMED
        }
        unreachable = findViewById(R.id.unreachable)
        address = findViewById(R.id.address)
        findViewById<Button>(R.id.address_go).setOnClickListener { connect() }
        findViewById<EditText>(R.id.address_typed).setOnEditorActionListener { _, action, _ ->
            (action == EditorInfo.IME_ACTION_GO).also { if (it) connect() }
        }
        onBackPressedDispatcher.addCallback(
            this,
            object : OnBackPressedCallback(true) {
                // A step back in the page. The wall stays: a frame has nothing behind it.
                override fun handleOnBackPressed() {
                    if (address.isVisible && kept.origin != null) {
                        address.isVisible = false
                        fullScreen()
                    } else {
                        web?.takeIf { it.canGoBack() }?.goBack()
                    }
                }
            },
        )
        getSystemService(ConnectivityManager::class.java).registerDefaultNetworkCallback(networks)
        if (kept.origin == null) askAddress() else open()
    }

    override fun onDestroy() {
        getSystemService(ConnectivityManager::class.java).unregisterNetworkCallback(networks)
        later.removeCallbacksAndMessages(null)
        web?.destroy()
        super.onDestroy()
    }

    override fun onStop() {
        super.onStop()
        CookieManager.getInstance().flush() // the pairing survives the plug being pulled
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus && !address.isVisible) fullScreen()
    }

    private fun fullScreen() {
        WindowCompat.getInsetsController(window, window.decorView).run {
            systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
            hide(WindowInsetsCompat.Type.systemBars())
        }
    }

    // ----- the page --------------------------------------------------------------------

    private fun open() {
        val origin = kept.origin ?: return askAddress()
        later.removeCallbacks(again)
        failed = false
        (web ?: newPage().also { web = it }).loadUrl("$origin/wall")
    }

    private fun forgetPage() {
        findViewById<ViewGroup>(R.id.page).removeAllViews()
        web?.destroy()
        web = null
    }

    private val again = Runnable { open() }

    private fun cannotReach() {
        failed = true
        unreachable.isVisible = true
        later.removeCallbacks(again)
        later.postDelayed(again, retries.wait())
    }

    @SuppressLint("SetJavaScriptEnabled") // Themi's own pages, and only those (below)
    private fun newPage(): WebView {
        val page = WebView(this)
        page.settings.run {
            javaScriptEnabled = true
            domStorageEnabled = true
            mediaPlaybackRequiresUserGesture = false // an alert's trill comes with no touch
            allowFileAccess = false
            allowContentAccess = false
            userAgentString = "$userAgentString ThemiApp/${BuildConfig.VERSION_NAME}"
        }
        listenForNight(page)
        page.webViewClient = Pages()
        page.webChromeClient = Asks()
        page.setBackgroundColor(getColor(R.color.paper))
        findViewById<ViewGroup>(R.id.page).run {
            removeAllViews()
            addView(page, ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
        }
        return page
    }

    // The wall says when it sleeps, one way, and only a page of Themi's own can.
    private fun listenForNight(page: WebView) {
        val origin = kept.origin ?: return
        if (!WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) return
        WebViewCompat.addWebMessageListener(page, "themiApp", setOf(origin)) { _, message, _, mainFrame, _ ->
            if (mainFrame) Night.brightness(message.data)?.let(::brightness)
        }
    }

    private fun brightness(level: Float) {
        if (window.attributes.screenBrightness == level) return
        window.attributes = window.attributes.apply { screenBrightness = level }
    }

    private inner class Pages : WebViewClient() {
        override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
            val origin = kept.origin ?: return true
            if (Address.isThemis(request.url.toString(), origin)) return false
            if (request.isForMainFrame) say(R.string.other_site)
            return true
        }

        override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
            if (request.isForMainFrame) cannotReach()
        }

        // Whatever stands in front of Themi answers for it while it restarts.
        override fun onReceivedHttpError(view: WebView, request: WebResourceRequest, answer: WebResourceResponse) {
            if (request.isForMainFrame && answer.statusCode in 502..504) cannotReach()
        }

        // A page that isn't the sleeping wall is as bright as by day, until it says otherwise.
        override fun onPageStarted(view: WebView, url: String, favicon: Bitmap?) = brightness(Night.DAY)

        override fun onPageFinished(view: WebView, url: String) {
            if (failed) return
            retries.reset()
            unreachable.isVisible = false
            CookieManager.getInstance().flush()
        }

        // The page's process crashed, or Android took its memory: a new one, not a closed app.
        override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
            (view.parent as? ViewGroup)?.removeView(view)
            view.destroy()
            if (view === web) {
                web = null
                cannotReach()
            }
            return true
        }
    }

    private inner class Asks : WebChromeClient() {
        override fun onPermissionRequest(request: PermissionRequest) {
            val origin = kept.origin
            if (origin == null || !Microphone.allowed(request.origin.toString(), origin, request.resources)) {
                request.deny()
            } else if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
                request.grant(arrayOf(Microphone.AUDIO))
            } else {
                asking?.deny()
                asking = request
                microphone.launch(Manifest.permission.RECORD_AUDIO)
            }
        }

        override fun onPermissionRequestCanceled(request: PermissionRequest) {
            if (asking === request) asking = null
        }

        override fun onShowFileChooser(
            view: WebView,
            callback: ValueCallback<Array<Uri>>,
            params: FileChooserParams,
        ): Boolean {
            choosing?.onReceiveValue(null)
            choosing = callback
            return try {
                files.launch(params.createIntent())
                true
            } catch (_: ActivityNotFoundException) {
                choosing = null
                false
            }
        }
    }

    // ----- the address -----------------------------------------------------------------

    private fun askAddress() {
        kept.origin?.let { findViewById<EditText>(R.id.address_typed).setText(it) }
        problem(null)
        address.isVisible = true
    }

    private fun connect() {
        val typed = findViewById<EditText>(R.id.address_typed).text.toString()
        when (val read = Address.read(typed)) {
            is Address.Typed.Bad -> problem(
                when (read.problem) {
                    Address.Problem.EMPTY -> R.string.address_empty
                    Address.Problem.NOT_HTTPS -> R.string.address_not_https
                    Address.Problem.UNREADABLE -> R.string.address_unreadable
                },
            )
            is Address.Typed.Good -> check(read.origin)
        }
    }

    private fun check(origin: String) {
        val go = findViewById<Button>(R.id.address_go)
        go.isEnabled = false
        problem(R.string.address_checking)
        thread {
            val answer = Health.ask(origin)
            runOnUiThread {
                if (isDestroyed) return@runOnUiThread
                go.isEnabled = true
                when (answer) {
                    Health.Answer.THEMI -> {
                        if (origin != kept.origin) forgetPage() // what it may do is by address
                        kept.origin = origin
                        address.isVisible = false
                        fullScreen()
                        retries.reset()
                        open()
                    }
                    Health.Answer.NOT_THEMI -> problem(R.string.address_not_themi)
                    Health.Answer.UNTRUSTED -> problem(R.string.address_untrusted)
                    Health.Answer.UNREACHABLE -> problem(R.string.address_unreachable)
                }
            }
        }
    }

    private fun problem(words: Int?) {
        findViewById<TextView>(R.id.address_problem).text = words?.let(::getString).orEmpty()
    }

    // ----- the menu --------------------------------------------------------------------

    private val held = Runnable {
        // The page's own press ends here, so letting go doesn't tap what's under the finger.
        val cancel = MotionEvent.obtain(0, 0, MotionEvent.ACTION_CANCEL, 0f, 0f, 0)
        super.dispatchTouchEvent(cancel)
        cancel.recycle()
        menu()
    }

    override fun dispatchTouchEvent(event: MotionEvent): Boolean {
        val density = resources.displayMetrics.density
        when (event.actionMasked) {
            MotionEvent.ACTION_DOWN ->
                if (corner.down(event.x / density, event.y / density)) later.postDelayed(held, Corner.HOLD)
            MotionEvent.ACTION_MOVE ->
                if (!corner.still(event.x / density, event.y / density)) later.removeCallbacks(held)
            else -> later.removeCallbacks(held)
        }
        return super.dispatchTouchEvent(event)
    }

    private fun menu() {
        val choices = listOf<Pair<Int, () -> Unit>>(
            R.string.menu_reload to { retries.reset(); open() },
            R.string.menu_update to ::update,
            R.string.menu_address to ::askAddress,
            R.string.menu_after_restart to ::afterRestart,
            (if (isHome()) R.string.menu_not_home else R.string.menu_be_home) to ::changeHome,
            R.string.menu_home to ::deviceHome,
        )
        AlertDialog.Builder(this)
            .setTitle(getString(R.string.menu_title, BuildConfig.VERSION_NAME))
            .setItems(choices.map { getString(it.first) }.toTypedArray()) { _, which -> choices[which].second() }
            .setNegativeButton(R.string.menu_close, null)
            .show()
    }

    private fun update() {
        val origin = kept.origin ?: return
        if (!packageManager.canRequestPackageInstalls()) {
            return explain(R.string.update_allow) {
                start(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, "package:$packageName".toUri()))
            }
        }
        say(R.string.update_checking)
        thread {
            val outcome = Update(applicationContext, origin).fetch()
            runOnUiThread {
                when (outcome) {
                    Update.Outcome.ASKED -> Unit // the installer's own screen comes next
                    Update.Outcome.UP_TO_DATE -> say(R.string.update_none)
                    Update.Outcome.NONE_THERE -> say(R.string.update_not_there)
                    Update.Outcome.FAILED -> say(R.string.update_failed)
                }
            }
        }
    }

    private fun afterRestart() {
        if (Settings.canDrawOverlays(this)) return say(R.string.after_restart_on)
        explain(R.string.after_restart_help) {
            start(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, "package:$packageName".toUri()))
        }
    }

    private val homeAlias get() = ComponentName(this, "io.github.madicen.themi.Home")

    private fun isHome() =
        packageManager.getComponentEnabledSetting(homeAlias) == PackageManager.COMPONENT_ENABLED_STATE_ENABLED

    private fun changeHome() {
        if (isHome()) return setHome(PackageManager.COMPONENT_ENABLED_STATE_DISABLED)
        explain(R.string.be_home_help) { setHome(PackageManager.COMPONENT_ENABLED_STATE_ENABLED) }
    }

    private fun setHome(state: Int) =
        packageManager.setComponentEnabledSetting(homeAlias, state, PackageManager.DONT_KILL_APP)

    /** The device's own home screen, even when Themi is the one the home button opens. */
    private fun deviceHome() {
        val home = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME)
        val own = packageManager.queryIntentActivities(home, PackageManager.MATCH_DEFAULT_ONLY)
            .map { it.activityInfo }
            .firstOrNull { it.packageName != packageName && it.packageName != "com.android.settings" }
        if (own != null) home.component = ComponentName(own.packageName, own.name)
        start(home.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }

    private fun start(intent: Intent) {
        try {
            startActivity(intent)
        } catch (_: ActivityNotFoundException) {
            say(R.string.no_settings)
        }
    }

    private fun explain(words: Int, then: () -> Unit) {
        AlertDialog.Builder(this)
            .setMessage(words)
            .setPositiveButton(R.string.go_on) { _, _ -> then() }
            .setNegativeButton(R.string.menu_close, null)
            .show()
    }

    private fun say(words: Int) = Toast.makeText(this, words, Toast.LENGTH_LONG).show()
}
