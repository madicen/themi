package io.github.madicen.themi

import android.Manifest
import android.annotation.SuppressLint
import android.app.AlertDialog
import android.content.ActivityNotFoundException
import android.content.ComponentName
import android.content.Intent
import android.content.pm.PackageManager
import android.content.res.Configuration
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
import android.webkit.URLUtil
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.EditText
import android.widget.RadioGroup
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
 * The wall, full screen, all day; or the website, on someone's own phone (`Kind`). Everything a person reads or decides is a page Themi draws;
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
    private var place: String? = null // the page to open next, when it isn't the first one
    private var saving: String? = null // the file whose place is being chosen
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
    private val saves = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        val from = saving
        val into = result.data?.data
        saving = null
        if (result.resultCode == RESULT_OK && from != null && into != null) save(from, into)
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
        setContentView(R.layout.main)
        // On a wall the bars are drawn over; the keyboard isn't: the page gets the room above it.
        // On a phone the page keeps clear of the bars and the camera too.
        ViewCompat.setOnApplyWindowInsetsListener(findViewById(R.id.root)) { root, insets ->
            val wall = kept.kind == Kind.WALL && !address.isVisible
            val bars = WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout()
            val room = insets.getInsets(WindowInsetsCompat.Type.ime() or if (wall) 0 else bars)
            root.updatePadding(room.left, room.top, room.right, room.bottom)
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
                // A step back in the page. The wall stays: a frame has nothing behind it. A
                // phone goes to whatever was open before, as from any app.
                override fun handleOnBackPressed() {
                    if (address.isVisible && kept.origin != null) {
                        address.isVisible = false
                        dress()
                    } else if (web?.canGoBack() == true) {
                        web?.goBack()
                    } else if (kept.kind != Kind.WALL) {
                        moveTaskToBack(true)
                    }
                }
            },
        )
        getSystemService(ConnectivityManager::class.java).registerDefaultNetworkCallback(networks)
        if (savedInstanceState == null) place = brought(intent)
        dress()
        if (kept.origin == null) askAddress() else open()
        if (savedInstanceState == null) fillIn(intent)
    }

    /** The app opened again by the browser: after signing in with Google, or to connect. */
    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        fillIn(intent)
        place = brought(intent) ?: return
        open()
    }

    /** The address from Themi's `/app` page, only while the app has none: a wall stays where it is. */
    private fun fillIn(intent: Intent) {
        if (kept.origin != null) return
        Links.connect(intent.dataString)?.let { findViewById<EditText>(R.id.address_typed).setText(it) }
    }

    private fun brought(intent: Intent): String? =
        kept.origin?.takeIf { kept.kind == Kind.PHONE }?.let { origin ->
            Links.fromBrowser(intent.dataString)?.let { origin + it }
        }

    override fun onStart() {
        super.onStart()
        web?.onResume()
        if (kept.kind == Kind.PHONE && unreachable.isVisible) open()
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
        if (kept.kind == Kind.PHONE) { // out of sight, it leaves the battery alone
            later.removeCallbacks(again)
            web?.onPause()
        }
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) dress()
    }

    /** A wall has no bars and never goes dark. A phone has both, as in any app. */
    private fun dress() {
        val wall = kept.kind == Kind.WALL
        stayLit(wall)
        WindowCompat.getInsetsController(window, window.decorView).run {
            if (wall && !address.isVisible) {
                systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
                hide(WindowInsetsCompat.Type.systemBars())
            } else {
                val night = resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK
                isAppearanceLightStatusBars = night != Configuration.UI_MODE_NIGHT_YES
                isAppearanceLightNavigationBars = isAppearanceLightStatusBars
                show(WindowInsetsCompat.Type.systemBars())
            }
        }
        ViewCompat.requestApplyInsets(findViewById(R.id.root))
    }

    private fun stayLit(on: Boolean) {
        val lit = WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON
        if (on) window.addFlags(lit) else window.clearFlags(lit)
    }

    // ----- the page --------------------------------------------------------------------

    private fun open() {
        val origin = kept.origin ?: return askAddress()
        later.removeCallbacks(again)
        failed = false
        val next = place ?: (origin + (kept.kind ?: Kind.WALL).start)
        place = null
        (web ?: newPage().also { web = it }).loadUrl(next)
    }

    /** The page there is, again. The wall starts over: it's only ever the one page. */
    private fun reload() {
        val here = web?.url
        val origin = kept.origin
        if (kept.kind == Kind.PHONE && !failed && origin != null && Address.isThemis(here, origin)) place = here
        retries.reset()
        open()
    }

    private fun forgetPage() {
        findViewById<ViewGroup>(R.id.page).removeAllViews()
        web?.destroy()
        web = null
    }

    private val again = Runnable { open() }

    /** `wanted`: the page that didn't come, which a phone tries again. A wall goes back to the wall. */
    private fun cannotReach(wanted: WebResourceRequest? = null) {
        failed = true
        if (kept.kind == Kind.PHONE && wanted?.method == "GET") place = wanted.url.toString()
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
            userAgentString = "$userAgentString ${(kept.kind ?: Kind.WALL).agent}/${BuildConfig.VERSION_NAME}"
        }
        if (kept.kind == Kind.WALL) listenForNight(page) else page.setDownloadListener(::choosePlace)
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
            if (request.isForMainFrame) outside(request.url.toString())
            return true
        }

        // Every page's address, `/session` moving on by itself included. Cooking and body
        // doubling keep a phone lit, which a WebView's page can't ask for.
        override fun doUpdateVisitedHistory(view: WebView, url: String, reloading: Boolean) {
            if (kept.kind == Kind.PHONE) stayLit(url.toUri().path.orEmpty().startsWith("/session"))
        }

        override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
            if (request.isForMainFrame) cannotReach(request)
        }

        // Whatever stands in front of Themi answers for it while it restarts.
        override fun onReceivedHttpError(view: WebView, request: WebResourceRequest, answer: WebResourceResponse) {
            if (request.isForMainFrame && answer.statusCode in 502..504) cannotReach(request)
        }

        // A page that isn't the sleeping wall is as bright as by day, until it says otherwise.
        override fun onPageStarted(view: WebView, url: String, favicon: Bitmap?) {
            brightness(Night.DAY)
            // Another site that came without being asked about above, as after a form
            // (linking a Google account): it isn't shown here either.
            val site = Address.originOf(url)
            if (site != null && site != kept.origin) {
                view.stopLoading()
                outside(url)
            }
        }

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

    /** Google refuses to sign anyone in inside an app, and other sites have no business here. */
    private fun outside(url: String) {
        if (kept.kind != Kind.PHONE) return say(R.string.other_site)
        if (!Links.outside(url)) return say(R.string.link_refused)
        start(Intent(Intent.ACTION_VIEW, url.toUri()).addCategory(Intent.CATEGORY_BROWSABLE), R.string.link_no_app)
    }

    // ----- files to keep ---------------------------------------------------------------

    @Suppress("UNUSED_PARAMETER") // what a DownloadListener is given
    private fun choosePlace(url: String, agent: String, named: String?, type: String?, size: Long) {
        val origin = kept.origin ?: return
        if (!Address.isThemis(url, origin)) return say(R.string.link_refused)
        val kind = type?.substringBefore(';')?.ifBlank { null } ?: "application/octet-stream"
        val choose = Intent(Intent.ACTION_CREATE_DOCUMENT)
            .addCategory(Intent.CATEGORY_OPENABLE)
            .setType(kind)
            .putExtra(Intent.EXTRA_TITLE, URLUtil.guessFileName(url, named, kind))
        saving = url
        try {
            saves.launch(choose)
        } catch (_: ActivityNotFoundException) {
            saving = null
            say(R.string.save_failed)
        }
    }

    private fun save(from: String, into: Uri) {
        thread {
            val saved = Save(applicationContext).fetch(from, into)
            runOnUiThread { say(if (saved) R.string.saved else R.string.save_failed) }
        }
    }

    // ----- the address -----------------------------------------------------------------

    private fun askAddress() {
        kept.origin?.let { findViewById<EditText>(R.id.address_typed).setText(it) }
        val kind = kept.kind ?: Kind.guess(resources.configuration.smallestScreenWidthDp)
        findViewById<RadioGroup>(R.id.kind).check(if (kind == Kind.PHONE) R.id.kind_phone else R.id.kind_wall)
        problem(null)
        address.isVisible = true
        dress()
    }

    private fun connect() {
        val typed = findViewById<EditText>(R.id.address_typed).text.toString()
        val phone = findViewById<RadioGroup>(R.id.kind).checkedRadioButtonId == R.id.kind_phone
        val kind = if (phone) Kind.PHONE else Kind.WALL
        when (val read = Address.read(typed)) {
            is Address.Typed.Bad -> problem(
                when (read.problem) {
                    Address.Problem.EMPTY -> R.string.address_empty
                    Address.Problem.NOT_HTTPS -> R.string.address_not_https
                    Address.Problem.UNREADABLE -> R.string.address_unreadable
                },
            )
            is Address.Typed.Good -> check(read.origin, kind, if (phone) Links.signIn(typed) else null)
        }
    }

    private fun check(origin: String, kind: Kind, signIn: String?) {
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
                        // What a page may do is by address, and what it says it's on is by kind.
                        if (origin != kept.origin || kind != kept.kind) forgetPage()
                        kept.origin = origin
                        kept.kind = kind
                        if (kind == Kind.PHONE && isHome()) setHome(PackageManager.COMPONENT_ENABLED_STATE_DISABLED)
                        findViewById<EditText>(R.id.address_typed).text = null // a sign-in link isn't left there
                        address.isVisible = false
                        place = signIn?.let { origin + it }
                        dress()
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
        val top = findViewById<View>(R.id.root).paddingTop // a phone's status bar isn't the page's corner
        when (event.actionMasked) {
            MotionEvent.ACTION_DOWN ->
                if (corner.down(event.x / density, (event.y - top) / density)) later.postDelayed(held, Corner.HOLD)
            MotionEvent.ACTION_MOVE ->
                if (!corner.still(event.x / density, (event.y - top) / density)) later.removeCallbacks(held)
            else -> later.removeCallbacks(held)
        }
        return super.dispatchTouchEvent(event)
    }

    private fun menu() {
        val anywhere = listOf<Pair<Int, () -> Unit>>(
            R.string.menu_reload to ::reload,
            R.string.menu_update to ::update,
            R.string.menu_address to ::askAddress,
        )
        val choices = if (kept.kind == Kind.PHONE) anywhere else anywhere + listOf<Pair<Int, () -> Unit>>(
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

    private fun start(intent: Intent, otherwise: Int = R.string.no_settings) {
        try {
            startActivity(intent)
        } catch (_: ActivityNotFoundException) {
            say(otherwise)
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
