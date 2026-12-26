#include "physics/strings.cpp"
#include <algorithm>
#include <complex>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <memory>
#include <sstream>
#include <vector>
using namespace std;
using C = complex<double>;
struct Osc {
  C z, rot;
  double mass, p, r;
};
struct Block {
  vector<Osc> a;
  int n;
  double loss;
};
double sq(double x) { return x * x; }
void require(bool yes) {
  if (!yes)
    throw runtime_error("audit input");
}
int main() {
  static_assert(piano::physics::lanes == 4);
  ofstream out("replay.csv");
  out << setprecision(17)
      << "id,row,frames,Ferr,analytic_err,wire_error,hammer_error,felt_error,"
         "step,rise,wire_delta,total_delta,felt_work_delta,end_delta,nfelt,"
         "nstep,nrise,worst_felt,peak_delta,mem_delta\n";
  for (string id : {"A0", "A1", "A2", "A3", "B0", "B1", "B2", "B3"}) {
    bool split = id[0] == 'B';
    int law = id[1] - 48;
    ifstream csv("../dynamic/" + id + ".csv"),
        f64("../dynamic/" + id + ".f64", ios::binary);
    string line;
    getline(csv, line);
    int rate = 0, index = -1;
    unique_ptr<piano::physics::Bank> bank;
    while (getline(csv, line)) {
      ++index;
      replace(line.begin(), line.end(), ',', ' ');
      istringstream in(line);
      double a[45];
      for (double &v : a)
        require(bool(in >> v));
      if (rate != a[0]) {
        rate = int(a[0]);
        bank = make_unique<piano::physics::Bank>(rate);
      }
      int midi = int(a[1]), N = int(a[5]);
      vector<double> ff(N);
      require(bool(f64.read((char *)ff.data(), 8 * N)));
      if (rate == 44100 && !(a[2] == 1 || a[2] == 127 || a[2] == 76) &&
          a[41] < .001)
        continue;
      if (rate == 44100 && a[4] != 1 && a[41] < .001)
        continue;
      auto &k = bank->keys[midi - 21];
      k.reset();
      k.strike(float(a[2]), float(a[3]), float(a[4]));
      require(k.dt == a[14] && k.vh == a[16] && k.felt.mass == a[15] &&
              k.stiffnessN == a[17] && k.felt.power == a[18] &&
              k.felt.hysteresis == a[19]);
      require((k.bPickup == 0) == (k.bShape == 0));
      vector<Block> b;
      for (int i = 0; i < 4 * k.count; i++) {
        auto &g = k.g[i / 4];
        auto val = [&](auto v) -> double { return piano::simd::get(v, i % 4); };
        double u = val(g.impulse);
        if (!u) {
          require(!val(g.shape) && !val(g.hProjection));
          continue;
        }
        Block t{{}, k.strings, val(g.commonLoss)};
        auto add = [&](C rot, double p, double w) {
          double m = arg(rot) * p / u;
          require(m > 0);
          t.a.push_back({{}, rot / abs(rot), m, w * p, abs(rot)});
        };
        for (int j = 0; j < t.n; j++)
          add({val(g.c[j]), val(g.s[j])}, val(g.shape), k.contactWeight[j]);
        add({val(g.hc), val(g.hs)}, val(g.hProjection), 1);
        if (i == 0 && k.bShape)
          add({k.bc, k.bs}, k.bShape, 1);
        b.push_back(t);
      }
      require(b.size() == a[6]);
      double h = k.dt, m = k.felt.mass, K = k.stiffnessN,
             q = (1. + k.felt.power) / 2., E = a[21],
             H = h * 1000 * q / k.felt.hysteresis /
                 pow(1000 * q * m / K, .5 / q);
      require(abs(h / H - a[20]) < 1e-15);
      float extra = k.extraLoss;
      double x = 0, y = 0, v = k.vh, U = 0, W = 0, D = 0, M = 0, total = E,
             fw = 0, peak = 0;
      double ef = 0, ea = 0, ew = 0, eh = 0, eu = 0, eg = 0, er = 0;
      int nf = 0, ng = 0, nr = 0, worst = -1;
      for (int i = 0; i < N; i++) {
        double d = 1.f - extra, F = ff[i], Yn = 0, Wn = 0, L = 0;
        extra = extra < 3e-8f ? 0.f : extra * k.lossRetention;
        for (auto &t : b) {
          // z = omega*q - i*v. Move origin to loaded equilibrium.
          for (auto &o : t.a)
            o.z -= F * o.p / o.mass;
          auto damp = [&]() {
            C sum{};
            for (int j = 0; j < t.n; j++)
              sum += t.a[j].r * t.a[j].z;
            int j = 0;
            for (auto &o : t.a) {
              C z = d * (o.z * o.r - (j++ < t.n ? t.loss * sum : C{}));
              if (split)
                z.real(o.z.real());
              L += .5 * o.mass * real((o.z - z) * conj(o.z + z));
              o.z = z;
            }
          };
          if (split)
            damp();
          for (auto &o : t.a)
            o.z *= o.rot;
          damp();
          for (auto &o : t.a) {
            o.z += F * o.p / o.mass;
            Yn += o.p * o.z.real();
            Wn += .5 * o.mass * norm(o.z);
          }
        }
        double X = x + h * v - .5 * h * h * F / m, V = v - h * F / m,
               Z = 1000 * (X - Yn);
        double s = pow(max(0., D), q), t = pow(max(0., Z), q), fac = 1,
               threshold = 0;
        auto relax = [&](double s, double m) {
          double freeTime =
              s == 0 ? H / 2 : clamp(2 * log(.5 * m / s), 0., H / 2);
          double mid = m * exp(-freeTime / 2);
          return mid + (s - mid) * (-expm1(freeTime - H / 2));
        };
        if (law == 2) {
          fac += 2 / (2 + H);
          threshold = M / (2 + H / 2);
          M = max((M + H * t) / (1 + H), M / (1 + H / 2));
        }
        if (law == 3) {
          double j = 2 * tanh(H / 2) / H;
          fac += j;
          M = relax(s, M);
          threshold = M * j / fac;
          M = relax(t, M);
        }
        double Un = .001 * K / (2 * q) *
                    (law < 2 ? t * t : .5 * M * M + 2 * sq(max(0., t - M / 2)));
        double pred = 0;
        if (law == 0)
          pred = K * pow(max(0., .5 * (D + Z)), 2 * q - 1);
        else if (t > threshold || s > threshold) {
          if (abs(Z - D) < 1.e-7 * max(Z, D) && min(s, t) > threshold) {
            double c = .5 * (D + Z), r = pow(c, q);
            pred = K * fac * (r - threshold) * r / c;
          } else
            pred = K * fac / (2 * q) *
                   (sq(max(0., t - threshold)) - sq(max(0., s - threshold))) /
                   (Z - D);
        }
        if (law < 2)
          pred *= clamp(1 + .001 * k.felt.hysteresis * (Z - D) / h, .18, 1.9);
        double T = .5 * m * V * V + Un + Wn, A = .001 * F * (Z - D),
               B = F * (Yn - y), e = (Un - U - A) / E;
        require(isfinite(T + L + pred + Z + F + M));
        ef = max(ef, abs(F - pred));
        ea = max(ea, abs(B - (Wn - W) - L) / E);
        ew = max(ew, (Wn - W - B) / E);
        eh = max(eh, abs(.5 * m * (V - v) * (V + v) + F * (X - x)) / E);
        if (e > eu) {
          eu = e;
          worst = i;
        }
        eg = max(eg, (T - total) / E);
        er = max(er, T / E - 1);
        nf += e > 1e-8;
        ng += (T - total) / E > 1e-8;
        nr += T / E > 1 + 1e-8;
        fw += A;
        x = X;
        v = V;
        D = Z;
        W = Wn;
        U = Un;
        y = Yn;
        total = T;
        peak = max(peak, .001 * D);
      }
      out << id << ',' << index << ',' << N;
      for (double val :
           {ef, ea, ew, eh, eu, eg, er, W / E - a[34], total / E - a[35],
            fw / E - a[37], .001 * D - a[31], double(nf), double(ng),
            double(nr), double(worst), peak - a[30], M - a[32]})
        out << ',' << val;
      out << '\n';
    }
    require(index == 3431 && f64.peek() == EOF);
  }
}
