from review_bench.diff import added_lines

DIFF = """\
diff --git a/src/repo.ts b/src/repo.ts
index 1111111..2222222 100644
--- a/src/repo.ts
+++ b/src/repo.ts
@@ -10,3 +10,4 @@ export class Repo {
 a
-b
+B
+C
 d
@@ -40,2 +41,3 @@
 x
+y
 z
\\ No newline at end of file
diff --git a/src/new.ts b/src/new.ts
new file mode 100644
--- /dev/null
+++ b/src/new.ts
@@ -0,0 +1,2 @@
+one
+two
diff --git a/src/old.ts b/src/old.ts
deleted file mode 100644
--- a/src/old.ts
+++ /dev/null
@@ -1,1 +0,0 @@
-gone
"""


def test_lignes_ajoutees_numerotees_dans_le_fichier_apres():
    assert added_lines(DIFF) == {
        "src/repo.ts": {11, 12, 42},
        "src/new.ts": {1, 2},
        "src/old.ts": set(),
    }


def test_hunk_sans_compte_explicite():
    diff = "--- a/f.ts\n+++ b/f.ts\n@@ -3 +3 @@\n-old\n+new\n"
    assert added_lines(diff) == {"f.ts": {3}}


def test_ligne_supprimee_qui_ressemble_a_un_en_tete():
    diff = (
        "--- a/db/schema.sql\n+++ b/db/schema.sql\n@@ -1,3 +1,3 @@\n"
        "--- ancien commentaire\n+++ nouveau commentaire\n select 1;\n"
        " select 2;\n"
    )
    assert added_lines(diff) == {"db/schema.sql": {1}}
