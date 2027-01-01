import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vendor"))

from pianotter.events import (
    parse_payload,
    parse_queue,
    parse_song,
    parse_station_names,
)


class EventParsingTests(unittest.TestCase):
    def test_payload_equals_in_value(self):
        fields = parse_payload("a=1\nurl=http://x?y=z\nflag\n\n")
        self.assertEqual(fields["a"], "1")
        self.assertEqual(fields["url"], "http://x?y=z")
        self.assertIn("flag", fields)

    def test_song_and_queue(self):
        payload = (
            "stationName=Today's Mix\n"
            "songStationName=\n"
            "pRet=1\n"
            "artist=Artist A\n"
            "title=Title A\n"
            "album=Album A\n"
            "coverArt=http://img/a.jpg\n"
            "rating=1\n"
            "detailUrl=http://detail/a\n"
            "pandoraId=TR:111\n"
            "songDuration=214\n"
            "artistNext0=Artist B\n"
            "titleNext0=Title B\n"
            "albumNext0=Album B\n"
            "coverArtNext0=\n"
            "ratingNext0=0\n"
            "detailUrlNext0=http://detail/b\n"
            "pandoraIdNext0=TR:222\n"
            "songDurationNext0=198\n"
            "artistNext1=Artist C\n"
            "titleNext1=Title C\n"
            "songDurationNext1=0\n"
        )
        fields = parse_payload(payload)
        song = parse_song(fields)
        self.assertEqual(song.title, "Title A")
        self.assertEqual(song.artist, "Artist A")
        self.assertEqual(song.album, "Album A")
        self.assertEqual(song.cover_art, "http://img/a.jpg")
        self.assertEqual(song.rating, 1)
        self.assertEqual(song.duration, 214)
        self.assertEqual(song.detail_url, "http://detail/a")
        self.assertEqual(song.pandora_id, "TR:111")
        queue = parse_queue(fields)
        self.assertEqual([q.title for q in queue], ["Title B", "Title C"])
        self.assertEqual(queue[0].duration, 198)
        self.assertEqual(queue[0].pandora_id, "TR:222")
        self.assertEqual(queue[1].duration, 0)
        self.assertEqual(queue[1].pandora_id, "")

    def test_song_with_weird_values(self):
        fields = parse_payload("title=A=B\nrating=notanint\nsongDuration=\n")
        song = parse_song(fields)
        self.assertEqual(song.title, "A=B")
        self.assertEqual(song.rating, 0)
        self.assertEqual(song.duration, 0)

    def test_station_names(self):
        fields = parse_payload(
            "stationCount=3\nstation0=Alpha\nstation1=Beta\nstation2=Gamma\n"
        )
        self.assertEqual(parse_station_names(fields), ["Alpha", "Beta", "Gamma"])
        self.assertEqual(parse_station_names({"stationCount": "0"}), [])


if __name__ == "__main__":
    unittest.main()
