package tn.mediscan.app;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.Context;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Bundle;
import android.provider.MediaStore;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.inputmethod.InputMethodManager;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileNotFoundException;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.HashMap;
import java.util.Map;

/**
 * Application Android de MediScan : une fenêtre sur le MediScan qui tourne sur votre PC (la lecture d'ordonnance et l'IA ont besoin du PC).
 * Au premier lancement elle demande l'adresse du PC ; ensuite elle ouvre directement MediScan.
 */
public final class MainActivity extends Activity {
    private static final int CHOIX_FICHIER = 1;
    private static final int NUIT = Color.parseColor("#0B1F3A"), TURQUOISE = Color.parseColor("#3FD0C6"), DOUX = Color.parseColor("#C5D3E3");

    private WebView web;
    private View connexion;
    private ProgressBar attente;
    private EditText champ;
    private TextView message;
    private Button bouton;
    private String serveur;
    private ValueCallback<Uri[]> retour;
    private File photo;                               // photo demandée à l'appareil photo
    private volatile File recu;                       // fichier à remettre à la page quand Android a fermé l'application entre-temps
    private volatile String typeRecu;

    @Override protected void onCreate(Bundle etat) {
        super.onCreate(etat);
        // Android peut fermer l'application pendant que l'appareil photo est ouvert (mémoire). Au retour, elle est recréée avec `etat` :
        // la photo demandée ne doit donc être effacée qu'à un vrai démarrage.
        if (etat == null) PhotoProvider.effacer(this);
        else if (etat.getString("photo") != null) photo = new File(PhotoProvider.dossier(this), etat.getString("photo"));
        FrameLayout racine = new FrameLayout(this);
        racine.setBackgroundColor(NUIT);
        web = creerWeb();
        connexion = creerConnexion();
        attente = new ProgressBar(this);
        racine.addView(web, new FrameLayout.LayoutParams(-1, -1));
        racine.addView(connexion, new FrameLayout.LayoutParams(-1, -1));
        racine.addView(attente, new FrameLayout.LayoutParams(dp(48), dp(48), Gravity.CENTER));
        setContentView(racine);
        serveur = Adresse.normaliser(getPreferences(MODE_PRIVATE).getString("serveur", null));
        if (serveur == null) demanderAdresse(null);
        else ouvrir(etat == null ? null : etat.getString("page"));
    }

    @Override protected void onSaveInstanceState(Bundle etat) {
        super.onSaveInstanceState(etat);
        if (photo != null) etat.putString("photo", photo.getName());
        if (Adresse.interne(web.getUrl(), serveur)) etat.putString("page", web.getUrl());
    }

    // ---------- fenêtre MediScan ----------
    private WebView creerWeb() {
        WebView w = new WebView(this);
        w.setBackgroundColor(NUIT);
        WebSettings s = w.getSettings();
        s.setJavaScriptEnabled(true);                 // l'interface de MediScan ; aucune passerelle vers le téléphone n'est exposée
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false);
        s.setGeolocationEnabled(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        s.setUserAgentString(s.getUserAgentString() + " MediScanAndroid/1.1");
        w.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView v, String url) {
                if (Adresse.interne(url, serveur)) return false;
                if ("mediscan://serveur".equals(url)) demanderAdresse(null);
                else ouvrirDehors(url);
                return true;
            }

            /** Remet à la page le fichier choisi avant la fermeture. L'adresse n'existe que dans l'application : rien n'est demandé au PC. */
            @Override public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r) {
                File f = recu;
                if (f == null || !(serveur + "/android/photo").equals(r.getUrl().toString()) || !"GET".equals(r.getMethod())) return null;
                try {
                    Map<String, String> entetes = new HashMap<String, String>();
                    entetes.put("Cache-Control", "no-store");
                    return new WebResourceResponse(typeRecu, null, 200, "OK", entetes, new FileInputStream(f));
                } catch (FileNotFoundException e) {
                    return null;
                }
            }

            @Override public void onPageFinished(WebView v, String url) {
                attente.setVisibility(View.GONE);
            }

            @Override public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
                if (r.isForMainFrame()) demanderAdresse("MediScan ne répond pas. Vérifiez que le PC est allumé, que MediScan est lancé et que le téléphone est sur le même réseau.");
            }
        });
        w.setWebChromeClient(new WebChromeClient() {
            @Override public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> suite, FileChooserParams p) {
                return choisirFichier(suite, p.isCaptureEnabled());
            }
        });
        return w;
    }

    private void ouvrir(String page) {
        connexion.setVisibility(View.GONE);
        web.setVisibility(View.VISIBLE);
        attente.setVisibility(View.VISIBLE);
        web.loadUrl(Adresse.interne(page, serveur) ? page : serveur + "/web/app");
    }

    private void ouvrirDehors(String url) {
        Uri u = Uri.parse(url);
        String s = u.getScheme();
        if (!"https".equals(s) && !"http".equals(s) && !"tel".equals(s) && !"mailto".equals(s)) return;
        try {
            startActivity(new Intent("tel".equals(s) ? Intent.ACTION_DIAL : Intent.ACTION_VIEW, u));
        } catch (ActivityNotFoundException e) {
            Toast.makeText(this, "Aucune application ne peut ouvrir ce lien.", Toast.LENGTH_LONG).show();
        }
    }

    // ---------- photo ou fichier d'ordonnance ----------
    private boolean choisirFichier(ValueCallback<Uri[]> suite, boolean appareilPhoto) {
        if (retour != null) retour.onReceiveValue(null);
        retour = suite;
        photo = null;
        Intent i;
        if (appareilPhoto) {
            PhotoProvider.effacer(this);              // une seule photo à la fois, jamais dans la galerie
            photo = new File(PhotoProvider.dossier(this), "ordonnance-" + System.currentTimeMillis() + ".jpg");
            Uri u = PhotoProvider.uri(photo);
            i = new Intent(MediaStore.ACTION_IMAGE_CAPTURE).putExtra(MediaStore.EXTRA_OUTPUT, u);
            i.setClipData(ClipData.newRawUri("", u));
            i.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
        } else {
            i = new Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*")
                    .putExtra(Intent.EXTRA_MIME_TYPES, new String[] {"image/jpeg", "image/png", "application/pdf"});
        }
        try {
            startActivityForResult(i, CHOIX_FICHIER);
        } catch (ActivityNotFoundException e) {
            repondre(null);
            Toast.makeText(this, appareilPhoto ? "Aucun appareil photo disponible." : "Aucune application pour choisir un fichier.", Toast.LENGTH_LONG).show();
        }
        return true;
    }

    private void repondre(Uri[] fichiers) {
        ValueCallback<Uri[]> r = retour;
        retour = null;
        if (r != null) r.onReceiveValue(fichiers);    // toujours répondre, sinon le bouton « Prendre une photo » ne marcherait plus
    }

    @Override protected void onActivityResult(int demande, int code, Intent donnees) {
        if (demande != CHOIX_FICHIER) return;
        File f = photo;
        photo = null;
        Uri u = null;
        if (code == RESULT_OK) {
            if (f != null) u = f.length() > 0 ? PhotoProvider.uri(f) : null;
            else if (donnees != null) u = donnees.getData();
        }
        if (retour != null) repondre(u == null ? null : new Uri[] {u});
        else if (u != null && serveur != null) remettre(u, f);      // la page qui attendait le fichier n'existe plus : on rouvre le scanner avec lui
    }

    private void remettre(final Uri u, final File deja) {
        final String type = deja != null ? "image/jpeg" : getContentResolver().getType(u);
        if (type == null || !(type.equals("image/jpeg") || type.equals("image/png") || type.equals("application/pdf"))) {
            Toast.makeText(this, "Choisissez une photo JPG ou PNG, ou un PDF.", Toast.LENGTH_LONG).show();
            return;
        }
        new Thread(new Runnable() {
            @Override public void run() {
                final File f = deja != null ? deja : copier(u);
                runOnUiThread(new Runnable() {
                    @Override public void run() {
                        if (isDestroyed()) return;
                        if (f == null) {
                            Toast.makeText(MainActivity.this, "Ce fichier n'a pas pu être lu. Réessayez.", Toast.LENGTH_LONG).show();
                            return;
                        }
                        typeRecu = type;
                        recu = f;
                        ouvrir(serveur + "/web/app/scanner?photo=1");
                    }
                });
            }
        }).start();
    }

    /** Copie privée d'un fichier choisi : son autorisation de lecture peut disparaître. 25 Mo au plus. */
    private File copier(Uri u) {
        File f = new File(PhotoProvider.dossier(this), "ordonnance-" + System.currentTimeMillis() + ".jpg");
        try {
            InputStream in = getContentResolver().openInputStream(u);
            if (in == null) return null;
            FileOutputStream out = new FileOutputStream(f);
            try {
                byte[] t = new byte[65536];
                long total = 0;
                for (int n; (n = in.read(t)) > 0; ) {
                    total += n;
                    if (total > 25L * 1024 * 1024) return null;
                    out.write(t, 0, n);
                }
            } finally {
                out.close();
                in.close();
            }
            return f.length() > 0 ? f : null;
        } catch (Exception e) {
            return null;
        }
    }

    // ---------- adresse du PC ----------
    private View creerConnexion() {
        LinearLayout l = new LinearLayout(this);
        l.setOrientation(LinearLayout.VERTICAL);
        l.setGravity(Gravity.CENTER_HORIZONTAL);
        l.setPadding(dp(28), dp(48), dp(28), dp(32));

        ImageView logo = new ImageView(this);
        logo.setImageResource(R.mipmap.ic_avant);
        logo.setContentDescription("MediScan");
        l.addView(logo, new LinearLayout.LayoutParams(dp(132), dp(132)));
        l.addView(texte("Connecter MediScan", 26, Color.WHITE, true, 8));
        l.addView(texte("MediScan fonctionne sur votre PC. Écrivez l'adresse affichée par le PC au lancement.", 16, DOUX, false, 10));

        champ = new EditText(this);
        champ.setHint("192.168.1.20");
        champ.setHintTextColor(Color.parseColor("#7C90A8"));
        champ.setTextColor(Color.WHITE);
        champ.setTextSize(20);
        champ.setSingleLine(true);
        champ.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        champ.setContentDescription("Adresse du PC");
        champ.setPadding(dp(16), dp(14), dp(16), dp(14));
        champ.setBackground(fond(Color.parseColor("#14304F"), Color.parseColor("#3A5878")));
        ajouter(l, champ, 26);

        message = texte("", 15, Color.parseColor("#FFC78A"), false, 12);
        message.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        l.addView(message);

        bouton = new Button(this);
        bouton.setText("Se connecter");
        bouton.setAllCaps(false);
        bouton.setTextSize(18);
        bouton.setTextColor(NUIT);
        bouton.setTypeface(Typeface.DEFAULT_BOLD);
        bouton.setMinHeight(dp(54));
        bouton.setBackground(fond(TURQUOISE, TURQUOISE));
        bouton.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) { verifier(); }
        });
        ajouter(l, bouton, 14);
        l.addView(texte("Le téléphone et le PC doivent être sur le même Wi-Fi. Évitez les Wi-Fi publics : les échanges ne sont pas chiffrés.", 14, DOUX, false, 20));

        ScrollView s = new ScrollView(this);
        s.setFillViewport(true);
        s.setBackgroundColor(NUIT);
        s.addView(l);
        return s;
    }

    private void demanderAdresse(String erreur) {
        web.setVisibility(View.GONE);
        attente.setVisibility(View.GONE);
        connexion.setVisibility(View.VISIBLE);
        message.setText(erreur == null ? "" : erreur);
        if (champ.getText().length() == 0 && serveur != null) champ.setText(serveur.replaceFirst("^http://", ""));
    }

    private void verifier() {
        final String adresse = Adresse.normaliser(champ.getText().toString());
        if (adresse == null) {
            message.setText("Cette adresse n'est pas valable. Exemple : 192.168.1.20");
            return;
        }
        ((InputMethodManager) getSystemService(Context.INPUT_METHOD_SERVICE)).hideSoftInputFromWindow(champ.getWindowToken(), 0);
        message.setText("Recherche du PC…");
        bouton.setEnabled(false);
        new Thread(new Runnable() {
            @Override public void run() {
                final boolean ok = repond(adresse);
                runOnUiThread(new Runnable() {
                    @Override public void run() {
                        if (isDestroyed()) return;
                        bouton.setEnabled(true);
                        if (!ok) {
                            message.setText("Aucun MediScan à cette adresse. Vérifiez l'adresse, le Wi-Fi, et que Windows a autorisé l'accès au réseau.");
                            return;
                        }
                        message.setText("");
                        serveur = adresse;
                        getPreferences(MODE_PRIVATE).edit().putString("serveur", adresse).apply();
                        web.clearHistory();
                        ouvrir(null);
                    }
                });
            }
        }).start();
    }

    /** Vrai si un MediScan répond : on n'ouvre pas une page inconnue où l'utilisateur taperait son mot de passe. */
    private static boolean repond(String adresse) {
        HttpURLConnection c = null;
        try {
            c = (HttpURLConnection) new URL(adresse + "/health").openConnection();
            c.setConnectTimeout(6000);
            c.setReadTimeout(6000);
            c.setInstanceFollowRedirects(false);
            if (c.getResponseCode() != 200) return false;
            InputStream in = c.getInputStream();
            ByteArrayOutputStream b = new ByteArrayOutputStream();
            byte[] t = new byte[1024];
            for (int n; b.size() < 8192 && (n = in.read(t)) > 0; ) b.write(t, 0, n);
            return b.toString("UTF-8").replace(" ", "").contains("\"status\":\"ok\"");
        } catch (Exception e) {
            return false;
        } finally {
            if (c != null) c.disconnect();
        }
    }

    // ---------- divers ----------
    @Override public void onBackPressed() {
        if (connexion.getVisibility() == View.VISIBLE || !web.canGoBack()) moveTaskToBack(true);
        else web.goBack();
    }

    @Override protected void onPause() { super.onPause(); web.onPause(); }
    @Override protected void onResume() { super.onResume(); web.onResume(); }

    @Override protected void onDestroy() {
        repondre(null);
        if (isFinishing()) PhotoProvider.effacer(this);      // fermée par Android pendant la prise de vue : la photo doit survivre
        ((ViewGroup) web.getParent()).removeView(web);
        web.destroy();
        super.onDestroy();
    }

    private int dp(int v) { return Math.round(v * getResources().getDisplayMetrics().density); }

    private TextView texte(String t, int taille, int couleur, boolean gras, int haut) {
        TextView v = new TextView(this);
        v.setText(t);
        v.setTextSize(taille);
        v.setTextColor(couleur);
        v.setGravity(Gravity.CENTER);
        if (gras) v.setTypeface(Typeface.DEFAULT_BOLD);
        v.setPadding(0, dp(haut), 0, 0);
        return v;
    }

    private void ajouter(LinearLayout l, View v, int haut) {
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, -2);
        p.topMargin = dp(haut);
        l.addView(v, p);
    }

    private GradientDrawable fond(int couleur, int bord) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(couleur);
        g.setStroke(dp(1), bord);
        g.setCornerRadius(dp(14));
        return g;
    }
}
