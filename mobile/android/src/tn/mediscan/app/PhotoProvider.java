package tn.mediscan.app;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;
import java.io.File;
import java.io.FileNotFoundException;

/** Prête à l'appareil photo un fichier privé, dans le cache de l'application : la photo d'ordonnance n'entre jamais dans la galerie. */
public final class PhotoProvider extends ContentProvider {
    static File dossier(Context c) {
        File d = new File(c.getCacheDir(), "photos");
        d.mkdirs();
        return d;
    }

    static Uri uri(File f) {
        return Uri.parse("content://tn.mediscan.app.photos/" + f.getName());
    }

    static void effacer(Context c) {
        File[] l = dossier(c).listFiles();
        if (l != null) for (File f : l) f.delete();
    }

    private File fichier(Uri u) throws FileNotFoundException {
        String nom = u.getLastPathSegment();
        if (nom == null || !nom.matches("ordonnance-\\d+\\.jpg")) throw new FileNotFoundException();
        return new File(dossier(getContext()), nom);
    }

    @Override public boolean onCreate() { return true; }

    @Override public ParcelFileDescriptor openFile(Uri u, String mode) throws FileNotFoundException {
        return ParcelFileDescriptor.open(fichier(u), ParcelFileDescriptor.parseMode(mode));
    }

    @Override public Cursor query(Uri u, String[] colonnes, String s, String[] a, String t) {
        String[] cols = colonnes == null ? new String[] {OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE} : colonnes;
        MatrixCursor c = new MatrixCursor(cols, 1);
        try {
            File f = fichier(u);
            Object[] v = new Object[cols.length];
            for (int i = 0; i < cols.length; i++) {
                if (OpenableColumns.DISPLAY_NAME.equals(cols[i])) v[i] = f.getName();
                else if (OpenableColumns.SIZE.equals(cols[i])) v[i] = f.length();
            }
            c.addRow(v);
        } catch (FileNotFoundException e) {
            return c;
        }
        return c;
    }

    @Override public String getType(Uri u) { return "image/jpeg"; }
    @Override public Uri insert(Uri u, ContentValues v) { return null; }
    @Override public int delete(Uri u, String s, String[] a) { return 0; }
    @Override public int update(Uri u, ContentValues v, String s, String[] a) { return 0; }
}
