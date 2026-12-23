package tn.mediscan.app;

import java.net.URI;
import java.util.Locale;

/** Adresse du PC où tourne MediScan. Sans dépendance Android : testée par tests/AdresseTest.java. */
final class Adresse {
    static final int PORT = 8000;

    private Adresse() { }

    /** « 192.168.1.5 » devient « http://192.168.1.5:8000 ». Null si l'adresse est invalide ou si elle ferait passer des données de santé en clair sur Internet. */
    static String normaliser(String saisie) {
        String s = saisie == null ? "" : saisie.trim();
        if (s.isEmpty() || s.indexOf(' ') >= 0) return null;
        if (!s.contains("://")) s = "http://" + s;
        try {
            URI u = new URI(s);
            String schema = u.getScheme() == null ? "" : u.getScheme().toLowerCase(Locale.ROOT), hote = u.getHost();
            boolean http = schema.equals("http");
            if (hote == null || hote.isEmpty() || u.getUserInfo() != null || !(http || schema.equals("https"))) return null;
            hote = hote.toLowerCase(Locale.ROOT);
            if (http && !privee(hote)) return null;
            int port = u.getPort();
            if (port == 0 || port > 65535) return null;
            if (port < 0) return http ? "http://" + hote + ":" + PORT : "https://" + hote;
            return schema + "://" + hote + ":" + port;
        } catch (Exception e) {
            return null;
        }
    }

    /** Réseau local : Wi-Fi de la maison, partage de connexion, câble USB. */
    static boolean privee(String hote) {
        if (hote.equals("localhost") || hote.endsWith(".local")) return true;
        String[] p = hote.split("\\.", -1);
        if (p.length != 4) return false;
        int[] n = new int[4];
        for (int i = 0; i < 4; i++) {
            if (!p[i].matches("\\d{1,3}")) return false;
            n[i] = Integer.parseInt(p[i]);
            if (n[i] > 255) return false;
        }
        return n[0] == 10 || n[0] == 127 || (n[0] == 192 && n[1] == 168) || (n[0] == 172 && n[1] >= 16 && n[1] <= 31) || (n[0] == 169 && n[1] == 254);
    }

    /** Vrai si l'URL appartient au serveur choisi (même schéma, même hôte, même port) : tout le reste s'ouvre dans le navigateur. */
    static boolean interne(String url, String serveur) {
        if (url == null || serveur == null || !url.startsWith(serveur)) return false;
        return url.length() == serveur.length() || "/?#".indexOf(url.charAt(serveur.length())) >= 0;
    }
}
