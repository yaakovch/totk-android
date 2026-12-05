package com.aure.totk.setup;

import android.content.ContentResolver;
import android.content.Context;
import android.database.Cursor;
import android.net.Uri;
import android.provider.DocumentsContract;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;

/** Storage Access Framework adapter. Reads only the chosen DLL, or five named files below the chosen model folder. */
final class FrameGenerationAssetImport {
    private FrameGenerationAssetImport() { }
    static void install(Context context, String engine, Uri uri) throws IOException {
        ContentResolver resolver = context.getContentResolver();
        File files = context.getFilesDir();
        if (engine.equals("lsfg")) {
            try (InputStream in = resolver.openInputStream(uri)) { FrameGenerationAssets.importDll(files, in); }
        } else if (engine.equals("mako")) {
            String root = DocumentsContract.getTreeDocumentId(uri);
            FrameGenerationAssets.importModel(files, name -> {
                Uri found = child(resolver, uri, root, name, false);
                if (found == null && !name.equals("LICENSE")) {
                    Uri directory = child(resolver, uri, root, "model", true);
                    if (directory != null) found = child(resolver, uri, DocumentsContract.getDocumentId(directory), name, false);
                }
                if (found == null) throw new IOException("Missing " + name + ". Choose the folder containing LICENSE and the model files.");
                return resolver.openInputStream(found);
            });
        } else throw new IOException("This engine has no imported model");
    }
    private static Uri child(ContentResolver resolver, Uri tree, String parent, String name, boolean directory) throws IOException {
        String[] columns = {DocumentsContract.Document.COLUMN_DOCUMENT_ID, DocumentsContract.Document.COLUMN_DISPLAY_NAME,
                DocumentsContract.Document.COLUMN_MIME_TYPE};
        Uri result = null;
        Uri listing = DocumentsContract.buildChildDocumentsUriUsingTree(tree, parent);
        try (Cursor cursor = resolver.query(listing, columns, null, null, null)) {
            if (cursor == null) throw new IOException("The selected folder could not be read");
            while (cursor.moveToNext()) {
                if (!name.equals(cursor.getString(1))) continue;
                boolean isDirectory = DocumentsContract.Document.MIME_TYPE_DIR.equals(cursor.getString(2));
                if (directory != isDirectory) throw new IOException("Wrong file type for " + name);
                if (result != null) throw new IOException("The selected folder contains duplicate " + name + " entries");
                result = DocumentsContract.buildDocumentUriUsingTree(tree, cursor.getString(0));
            }
        } catch (SecurityException denied) { throw new IOException("The selected folder is no longer readable", denied); }
        return result;
    }
}
