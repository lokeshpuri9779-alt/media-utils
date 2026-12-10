import hashlib, json, tempfile, unittest
from pathlib import Path
from PIL import Image
from astra.review_only_animal_art import generate_review_only_sprites

class ReviewOnlyAnimalArtTests(unittest.TestCase):
    def test_transparent_sprites_are_review_only_and_not_manifest_approved(self):
        with tempfile.TemporaryDirectory() as root:
            result = generate_review_only_sprites([
                {"content_id":"fox-1","story_subject":"fox"},
                {"content_id":"owl-1","story_subject":"owl"},
                {"content_id":"human-1","story_subject":"human"}], root)
            self.assertEqual(result["generated"],2)
            rows = json.loads(Path(result["review_queue"]).read_text())["assets"]
            self.assertEqual({r["species"] for r in rows},{"fox","owl"})
            for row in rows:
                self.assertEqual(row["status"],"review_only")
                self.assertFalse(row["production_eligible"])
                self.assertEqual(row["continuity_status"],"not_verified")
                path = Path(root)/row["path"]
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),row["sha256"])
                with Image.open(path) as im:
                    self.assertEqual((im.size,im.mode),((512,512),"RGBA"))
                    self.assertLess(im.getchannel("A").getextrema()[0],255)
                    self.assertIsNotNone(im.getchannel("A").getbbox())
            self.assertFalse((Path(root)/"art"/"manifest.json").exists())

    def test_ambiguous_or_unsupported_species_are_skipped(self):
        with tempfile.TemporaryDirectory() as root:
            result = generate_review_only_sprites([
                {"content_id":"ambiguous","story_subject":"fox and rabbit"},
                {"content_id":"unsupported","story_subject":"dragon"},
                {"content_id":"no-id","story_subject":"otter"}],root)
            self.assertEqual(result["generated"],0)

if __name__ == "__main__": unittest.main()
