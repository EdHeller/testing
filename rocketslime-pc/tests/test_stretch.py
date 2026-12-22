import os, sys, unittest, math
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PIL import Image
from rspc.engine import stretch as st


class StretchTests(unittest.TestCase):
    def test_matrix_axes(self):
        a, b, c, d = st.stretch_matrix(2, 2.0, 0.5)          # right
        self.assertAlmostEqual(a, 2.0); self.assertAlmostEqual(d, 0.5); self.assertAlmostEqual(b, 0)
        a, b, c, d = st.stretch_matrix(0, 2.0, 0.5)          # up
        self.assertAlmostEqual(a, 0.5); self.assertAlmostEqual(d, 2.0)

    def test_all_eight_directions_scale_along_their_axis(self):
        for k in range(8):
            ux, uy = st.unit(k)
            a, b, c, d = st.stretch_matrix(k, 3.0, 0.4)
            vx, vy = a * ux + b * uy, c * ux + d * uy          # image of the direction vector
            self.assertAlmostEqual(math.hypot(vx, vy), 3.0, places=6, msg=f"dir {k}")
            px, py = -uy, ux                                    # perpendicular
            wx, wy = a * px + b * py, c * px + d * py
            self.assertAlmostEqual(math.hypot(wx, wy), 0.4, places=6, msg=f"dir {k}")

    def test_scales_grow_smoothly_and_keep_roughly_constant_area(self):
        prev = 0
        for i in range(0, 11):
            sp, sq = st.scales_for(i / 10)
            self.assertGreaterEqual(sp, prev); prev = sp
            self.assertAlmostEqual(sp * sq, sp ** 0.5, places=6)
        self.assertEqual(st.scales_for(0.0), (1.0, 1.0))

    def test_image_gets_longer_along_direction_and_anchor_stays(self):
        img = Image.new("RGBA", (20, 20), (255, 0, 0, 255))         # sprite centred: origin (-10,-10)
        out, (ox, oy) = st.stretch_image(img, (-10, -10), 2, 2.0, 1.0, anchor_back=10)  # stretch right
        self.assertEqual(out.size[1], 20)                           # height unchanged
        self.assertGreater(out.size[0], 38)                         # ~2x wide

    def test_trailing_edge_is_fixed(self):
        img = Image.new("RGBA", (20, 20), (255, 0, 0, 255))
        out, (ox, oy) = st.stretch_image(img, (-10, -10), 2, 2.0, 1.0, anchor_back=10)
        self.assertEqual(ox, -10)                                   # left edge at -10 == anchor, so it stays


if __name__ == "__main__":
    unittest.main()
