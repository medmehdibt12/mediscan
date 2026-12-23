package tn.mediscan.app;

/** Test sans dépendance : java tn.mediscan.app.AdresseTest */
public final class AdresseTest {
    static int n;

    static void egal(String attendu, String obtenu) {
        n++;
        if (attendu == null ? obtenu != null : !attendu.equals(obtenu)) throw new AssertionError("attendu " + attendu + ", obtenu " + obtenu);
    }

    static void interne(boolean attendu, String url) {
        egal(String.valueOf(attendu), String.valueOf(Adresse.interne(url, "http://192.168.1.5:8000")));
    }

    public static void main(String[] a) {
        egal("http://192.168.1.5:8000", Adresse.normaliser(" 192.168.1.5 "));
        egal("http://192.168.1.5:8000", Adresse.normaliser("192.168.1.5:8000"));
        egal("http://192.168.137.1:9000", Adresse.normaliser("http://192.168.137.1:9000/web/app"));
        egal("http://localhost:8000", Adresse.normaliser("LOCALHOST"));
        egal("http://pc-mahdi.local:8000", Adresse.normaliser("pc-mahdi.local"));
        egal("https://mediscan.exemple.tn", Adresse.normaliser("https://mediscan.exemple.tn/web/"));
        egal("http://172.31.0.4:8000", Adresse.normaliser("172.31.0.4"));
        for (String s : new String[] {null, "", "  ", "192.168.1", "192.168.1.300", "8.8.8.8", "172.32.0.1", "http://mediscan.exemple.tn", "exemple.com", "ftp://192.168.1.5", "javascript:alert(1)",
                "file:///etc/hosts", "http://192.168.1.5@pirate.com", "http://moi:mdp@192.168.1.5", "192.168.1.5:0", "192.168.1.5:99999", "192.168.1.5 8000", "192.168.1.5.pirate.com"}) egal(null, Adresse.normaliser(s));
        interne(true, "http://192.168.1.5:8000");
        interne(true, "http://192.168.1.5:8000/web/app");
        interne(false, "http://192.168.1.5:80001/web");
        interne(false, "http://192.168.1.5:8000.pirate.com/");
        interne(false, "http://192.168.1.5:8000@pirate.com/");
        interne(false, "https://www.ameli.fr/");
        interne(false, null);
        System.out.println(n + " vérifications réussies");
    }
}
