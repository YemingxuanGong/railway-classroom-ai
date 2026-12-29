package com.hunan.railwayclassroom;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.graphics.Bitmap;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.Uri;
import android.net.http.SslError;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.webkit.CookieManager;
import android.webkit.SslErrorHandler;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;

import java.util.Locale;

public final class MainActivity extends Activity {
    private static final String HOST = "railway-classroom-ai.onrender.com";
    private static final String PUBLIC_URL = "https://" + HOST + "/";
    private static final String TEACHER_URL = "https://" + HOST + "/admin";
    private static final long SPLASH_MINIMUM_MS = 850L;
    private static final long WAKE_HINT_MS = 18_000L;
    private static final long CONNECT_TIMEOUT_MS = 120_000L;

    private final Handler handler = new Handler(Looper.getMainLooper());

    private LinearLayout homeScreen;
    private LinearLayout webScreen;
    private LinearLayout loadingOverlay;
    private WebView webView;
    private TextView pageTitle;
    private TextView loadingTitle;
    private TextView loadingNote;
    private ProgressBar loadingProgress;
    private Button retryButton;

    private String currentUrl = "";
    private boolean pageLoading;
    private boolean mainFrameFailed;

    private final Runnable wakeHintRunnable = () -> {
        if (pageLoading) {
            loadingNote.setText(R.string.loading_waiting);
        }
    };

    private final Runnable timeoutRunnable = () -> {
        if (pageLoading) {
            loadingNote.setText(R.string.loading_timeout);
            retryButton.setVisibility(View.VISIBLE);
        }
    };

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);

        homeScreen = findViewById(R.id.home_screen);
        webScreen = findViewById(R.id.web_screen);
        loadingOverlay = findViewById(R.id.loading_overlay);
        webView = findViewById(R.id.railway_webview);
        pageTitle = findViewById(R.id.native_page_title);
        loadingTitle = findViewById(R.id.loading_title);
        loadingNote = findViewById(R.id.loading_note);
        loadingProgress = findViewById(R.id.loading_progress);
        retryButton = findViewById(R.id.retry_button);

        configureWebView();

        findViewById(R.id.open_student_button).setOnClickListener(
                view -> openUrl(PUBLIC_URL, getString(R.string.page_student)));
        findViewById(R.id.open_teacher_button).setOnClickListener(
                view -> openUrl(TEACHER_URL, getString(R.string.page_teacher)));
        findViewById(R.id.native_back_button).setOnClickListener(view -> handleBack());
        retryButton.setOnClickListener(view -> retryCurrentPage());

        showNativeSplash();
    }

    private void configureWebView() {
        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setDatabaseEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setJavaScriptCanOpenWindowsAutomatically(false);
        settings.setSupportMultipleWindows(false);
        settings.setMediaPlaybackRequiresUserGesture(true);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setCacheMode(WebSettings.LOAD_DEFAULT);
        settings.setUserAgentString(
                settings.getUserAgentString() + " RailwayClassroomAndroid/1.0.0");

        CookieManager cookieManager = CookieManager.getInstance();
        cookieManager.setAcceptCookie(true);
        cookieManager.setAcceptThirdPartyCookies(webView, false);

        webView.setBackgroundColor(getColor(R.color.cream));
        webView.setOverScrollMode(View.OVER_SCROLL_NEVER);
        webView.setWebViewClient(new RailwayWebViewClient());
    }

    private void showNativeSplash() {
        homeScreen.setVisibility(View.VISIBLE);
        webScreen.setVisibility(View.GONE);
        loadingOverlay.setAlpha(1f);
        loadingOverlay.setVisibility(View.VISIBLE);
        loadingTitle.setText(R.string.app_name);
        loadingNote.setText(R.string.home_intro);
        loadingProgress.setVisibility(View.GONE);
        retryButton.setVisibility(View.GONE);

        handler.postDelayed(() -> loadingOverlay.animate()
                .alpha(0f)
                .setDuration(240L)
                .withEndAction(() -> {
                    loadingOverlay.setVisibility(View.GONE);
                    loadingOverlay.setAlpha(1f);
                })
                .start(), SPLASH_MINIMUM_MS);
    }

    private void openUrl(String url, String title) {
        currentUrl = url;
        pageTitle.setText(title);
        homeScreen.setVisibility(View.GONE);
        webScreen.setVisibility(View.VISIBLE);

        if (!hasNetwork()) {
            showLoadError(getString(R.string.offline_title), getString(R.string.offline_note));
            return;
        }
        loadCurrentUrl();
    }

    private void loadCurrentUrl() {
        if (currentUrl.isEmpty()) {
            return;
        }
        mainFrameFailed = false;
        pageLoading = true;
        loadingOverlay.animate().cancel();
        loadingOverlay.setAlpha(1f);
        loadingOverlay.setVisibility(View.VISIBLE);
        loadingTitle.setText(R.string.loading_wakeup);
        loadingNote.setText(R.string.loading_note);
        loadingProgress.setVisibility(View.VISIBLE);
        retryButton.setVisibility(View.VISIBLE);
        retryButton.setEnabled(true);

        clearLoadingCallbacks();
        handler.postDelayed(wakeHintRunnable, WAKE_HINT_MS);
        handler.postDelayed(timeoutRunnable, CONNECT_TIMEOUT_MS);
        webView.setVisibility(View.VISIBLE);
        webView.loadUrl(currentUrl);
    }

    private void retryCurrentPage() {
        retryButton.setEnabled(false);
        if (!hasNetwork()) {
            showLoadError(getString(R.string.offline_title), getString(R.string.offline_note));
            retryButton.setEnabled(true);
            return;
        }
        loadCurrentUrl();
    }

    private void showLoadError(String title, String note) {
        pageLoading = false;
        clearLoadingCallbacks();
        loadingOverlay.animate().cancel();
        loadingOverlay.setAlpha(1f);
        loadingOverlay.setVisibility(View.VISIBLE);
        loadingTitle.setText(title);
        loadingNote.setText(note);
        loadingProgress.setVisibility(View.GONE);
        retryButton.setVisibility(View.VISIBLE);
        retryButton.setEnabled(true);
    }

    private void hideLoadingOverlay() {
        pageLoading = false;
        clearLoadingCallbacks();
        loadingOverlay.animate()
                .alpha(0f)
                .setDuration(180L)
                .withEndAction(() -> {
                    loadingOverlay.setVisibility(View.GONE);
                    loadingOverlay.setAlpha(1f);
                })
                .start();
    }

    private void clearLoadingCallbacks() {
        handler.removeCallbacks(wakeHintRunnable);
        handler.removeCallbacks(timeoutRunnable);
    }

    private boolean hasNetwork() {
        ConnectivityManager manager = getSystemService(ConnectivityManager.class);
        if (manager == null) {
            return false;
        }
        Network network = manager.getActiveNetwork();
        if (network == null) {
            return false;
        }
        NetworkCapabilities capabilities = manager.getNetworkCapabilities(network);
        return capabilities != null
                && capabilities.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET);
    }

    private String normalizeHost(Uri uri) {
        String host = uri.getHost();
        return host == null ? "" : host.toLowerCase(Locale.ROOT);
    }

    private boolean isInternalUrl(Uri uri) {
        String scheme = uri.getScheme();
        return "https".equalsIgnoreCase(scheme) && HOST.equals(normalizeHost(uri));
    }

    private void openExternal(Uri uri) {
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, uri));
        } catch (ActivityNotFoundException ignored) {
            // No browser is available; keep the current page open.
        }
    }

    private void keepTargetBlankLinksInWebView() {
        String script = "(function(){"
                + "document.addEventListener('click',function(e){"
                + "var a=e.target&&e.target.closest?e.target.closest('a[target=\\\"_blank\\\"]'):null;"
                + "if(a&&a.href){e.preventDefault();window.location.href=a.href;}"
                + "},true);"
                + "})();";
        webView.evaluateJavascript(script, null);
    }

    private void handleBack() {
        if (webScreen.getVisibility() != View.VISIBLE) {
            finish();
            return;
        }
        if (webView.canGoBack()) {
            webView.goBack();
            return;
        }
        pageLoading = false;
        webView.stopLoading();
        clearLoadingCallbacks();
        loadingOverlay.setVisibility(View.GONE);
        webScreen.setVisibility(View.GONE);
        homeScreen.setVisibility(View.VISIBLE);
    }

    @Override
    public void onBackPressed() {
        handleBack();
    }

    @Override
    protected void onDestroy() {
        handler.removeCallbacksAndMessages(null);
        if (webView != null) {
            webView.stopLoading();
            webView.setWebViewClient(new WebViewClient());
            webView.destroy();
        }
        super.onDestroy();
    }

    private final class RailwayWebViewClient extends WebViewClient {
        @Override
        public void onPageStarted(WebView view, String url, Bitmap favicon) {
            mainFrameFailed = false;
            pageLoading = true;
        }

        @Override
        public void onPageFinished(WebView view, String url) {
            if (mainFrameFailed) {
                return;
            }
            keepTargetBlankLinksInWebView();
            hideLoadingOverlay();
        }

        @Override
        public void onReceivedError(
                WebView view,
                WebResourceRequest request,
                WebResourceError error) {
            if (request.isForMainFrame()) {
                mainFrameFailed = true;
                showLoadError(
                        getString(R.string.load_error_title),
                        getString(R.string.load_error_note));
            }
        }

        @Override
        public void onReceivedHttpError(
                WebView view,
                WebResourceRequest request,
                WebResourceResponse errorResponse) {
            if (request.isForMainFrame() && errorResponse.getStatusCode() >= 400) {
                mainFrameFailed = true;
                showLoadError(
                        getString(R.string.load_error_title),
                        getString(R.string.load_error_note));
            }
        }

        @Override
        public void onReceivedSslError(
                WebView view,
                SslErrorHandler handler,
                SslError error) {
            handler.cancel();
            mainFrameFailed = true;
            showLoadError(
                    getString(R.string.load_error_title),
                    getString(R.string.load_error_note));
        }

        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            Uri uri = request.getUrl();
            if (isInternalUrl(uri)) {
                if (uri.getPath() != null && uri.getPath().startsWith("/admin")) {
                    pageTitle.setText(R.string.page_teacher);
                } else {
                    pageTitle.setText(R.string.page_student);
                }
                return false;
            }
            openExternal(uri);
            return true;
        }
    }
}
