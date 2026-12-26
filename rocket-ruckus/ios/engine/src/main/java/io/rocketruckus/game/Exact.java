package io.rocketruckus.game;

/**
 * Browsers' own sin, cos, atan2 and hypot differ in the last digit between processors, which is enough to change how
 * a tower falls. These use only plain arithmetic, so they give the same answer everywhere. The build swaps them in for
 * the ones in java.lang.Math. The series and constants are those of the freely distributable fdlibm (Sun Microsystems, 1993).
 */
public final class Exact {
    private Exact() {}

    /** Quarter turns in x, for sizes far beyond any angle in the game. */
    private static double quarters(double x) { return Math.floor(x * 6.36619772367581382433e-01 + 0.5); }

    private static double turned(double x, int shift) {
        double n = quarters(x);
        // x - n * pi / 2, with pi / 2 in three pieces to lose no digits
        double r = x - n * 1.57079632673412561417e+00;
        double t = r;
        double w = n * 6.07710050630396597660e-11;
        r = t - w;
        w = n * 2.02226624879595063154e-21 - ((t - r) - w);
        double y = r - w;
        double tail = (r - y) - w;
        int q = ((int) n + shift) & 3;
        double v = (q & 1) == 0 ? kernelSin(y, tail) : kernelCos(y, tail);
        return q < 2 ? v : -v;
    }

    public static double sin(double x) { return turned(x, 0); }
    public static double cos(double x) { return turned(x, 1); }

    private static double kernelSin(double x, double y) {
        double z = x * x, v = z * x;
        double r = 8.33333333332248946124e-03 + z * (-1.98412698298579493134e-04 + z * (2.75573137070700676789e-06
            + z * (-2.50507602534068634195e-08 + z * 1.58969099521155010221e-10)));
        return x - ((z * (0.5 * y - v * r) - y) - v * -1.66666666666666324348e-01);
    }

    private static double kernelCos(double x, double y) {
        double z = x * x;
        double r = z * (4.16666666666666019037e-02 + z * (-1.38888888888741095749e-03 + z * (2.48015872894767294178e-05
            + z * (-2.75573143513906633035e-07 + z * (2.08757232129817482790e-09 + z * -1.13596475577881948265e-11)))));
        double h = 0.5 * z, w = 1 - h;
        return w + (((1 - w) - h) + (z * r - x * y));
    }

    private static final double[] HI = {4.63647609000806093515e-01, 7.85398163397448278999e-01, 9.82793723247329054082e-01, 1.57079632679489655800e+00};
    private static final double[] LO = {2.26987774529616870924e-17, 3.06161699786838301793e-17, 1.39033110312309984516e-17, 6.12323399573676603587e-17};
    private static final double[] A = {3.33333333333329318027e-01, -1.99999999998764832476e-01, 1.42857142725034663711e-01,
        -1.11111104054623557880e-01, 9.09088713343650656196e-02, -7.69187620504482999495e-02, 6.66107313738753120669e-02,
        -5.83357013379057348645e-02, 4.97687799461593236017e-02, -3.65315727442169155270e-02, 1.62858201153657823623e-02};

    /** For x of 0 and up. */
    private static double atan(double x) {
        int id;
        if (x > 1e18) return HI[3];
        if (x < 0.4375) id = -1;
        else if (x < 0.6875) { id = 0; x = (2 * x - 1) / (2 + x); }
        else if (x < 1.1875) { id = 1; x = (x - 1) / (x + 1); }
        else if (x < 2.4375) { id = 2; x = (x - 1.5) / (1 + 1.5 * x); }
        else { id = 3; x = -1 / x; }
        double z = x * x, w = z * z;
        double s1 = z * (A[0] + w * (A[2] + w * (A[4] + w * (A[6] + w * (A[8] + w * A[10])))));
        double s2 = w * (A[1] + w * (A[3] + w * (A[5] + w * (A[7] + w * A[9]))));
        return id < 0 ? x - x * (s1 + s2) : HI[id] - ((x * (s1 + s2) - LO[id]) - x);
    }

    public static double atan2(double y, double x) {
        if (x == 0 && y == 0) return x < 0 || 1 / x < 0 ? Math.PI : 0;
        double a = x == 0 ? HI[3] : atan(Math.abs(y / x));
        if (x < 0) a = Math.PI - (a - 1.2246467991473531772e-16);
        return y < 0 ? -a : a;
    }

    /** Good for the game's sizes; no care for overflow. */
    public static double hypot(double x, double y) { return Math.sqrt(x * x + y * y); }
}
