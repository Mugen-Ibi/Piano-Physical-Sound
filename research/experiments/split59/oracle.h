// Double oracle in (x,U). The force response is the free rotation about the
// static equilibrium, not a call to hold59. No engine state is used after a
// prediction starts until the engine has run and the endpoints are compared.
struct State { double x,u; };
struct Wave {
    double w,a,m,p,b,h,loss,weight;
    V *x,*v; int lane;
    double ratio() const {return a/w;}
    double energy(State s) const {return .5*m*(sq(s.u)+(1+sq(ratio()))*sq(s.x));}
    State read(const Key& k) const {
        double X=x?simd::get(*x,lane):k.bx,V0=v?simd::get(*v,lane):k.bv;
        return {X,V0-ratio()*X};
    }
    State center(State s,double F,double t=1) const {
        double ex=std::exp(-a*t),c=ex*std::cos(w*t),d=ex*std::sin(w*t),q=ratio();
        double eq=b*weight*F/(w*(1+sq(q)));
        return {eq+(c+q*d)*(s.x-eq)+d*s.u,(c-q*d)*s.u-(1+q*q)*d*(s.x-eq)};
    }
    double wire(State s,double F) const {
        constexpr double roots[]={.1834346424956498,.525532409916329,.7966664774136267,.9602898564975363};
        constexpr double ws[]={.362683783378362,.3137066458778873,.2223810344533745,.1012285362903763};
        double d=0;
        for(int i=0;i<4;++i) for(int dir:{-1,1})
            d+=ws[i]*a*m*sq(center(s,F,.5*(1+dir*roots[i])).u);
        return d;
    }
};
struct Row { int start,n; double leak; bool normal; };
struct Bank59 {
    std::vector<Wave> wave;
    std::vector<Row> row;
    std::vector<State> init, pre, end;
    int S;
    explicit Bank59(Key &k): S(k.strings) {
        const auto scale=scaleAt(k.midi);
        const Regulation r(k.midi);
        for(int n=1;n<=96;++n) {
            auto &z=k.g[(n-1)/lanes]; int l=(n-1)%lanes;
            auto g=[&](const V &v){return double(simd::get(v,l));};
            if(!g(z.hs)) break;
            const float fn=partial(scale.f,scale.b,n);
            const auto rates=lossRates(r,scale,partition(r,n,fn),n,fn);
            auto append=[&](double w,double a,double p,V *x,V *v,double foot) {
                double b=g(z.impulse);
                CHECK(b!=0);
                double m=p*w/b;
                CHECK(w>0 && a>=0 && m>0 && std::isfinite(m));
                wave.push_back({w,a,m,p,b,foot,0,1,x,v,l});
            };
            row.push_back({int(wave.size()),S,g(z.commonLoss),true});
            for(int j=0;j<S;++j) {
                float d=r.offsetCents(j,n,fn,scale.b,S);
                float w=2*pi*fn*std::exp2(d/1200.f)*k.dt;
                append(w,k.dt*rates.wire,g(z.shape),&z.x[j],&z.v[j],g(z.felt));
            }
            auto [offset,fraction,separation]=lateralPair(r,n,fn);
            float hw=2*pi*(fn+offset)*k.dt;
            row.push_back({int(wave.size()),1,0,false});
            append(hw,k.dt*rates.lateral,g(z.hProjection),&z.hx,&z.hv,g(z.felt));
            if(n==1 && k.bPickup!=0) {
                float secondary=std::exp(-k.dt*rates.lateral)*std::exp(k.dt*.95f*r.upperTreble);
                row.push_back({int(wave.size()),1,0,false});
                append(hw-2*pi*separation*k.dt,-std::log(double(secondary)),k.bShape,nullptr,nullptr,1);
            }
        }
        init.resize(wave.size()); pre=init; end=init;
    }
    double energy(const Key& k) const {
        double e=0;
        for(auto &w:wave) e+=w.energy(w.read(k));
        return e;
    }
    void start(const Key& k,float damper,int type) {
        for(auto &r:row) for(int j=0;j<r.n;++j) {
            int i=r.start+j; Wave &w=wave[i];
            init[i]=w.read(k);
            bool normal=r.normal;
            w.weight=normal?k.contactWeight[j]:1.;
            double ped=normal?k.pedalLoss:k.slideLoss;
            w.loss=1.-(damper-k.pedalLoss)-(type && w.x?0:w.h*ped);
            if(type==2 && w.x) w.loss=1;
            CHECK(w.loss>=0 && w.loss<=1);
        }
    }
    // Physical losses are derived from the mass metric, including cross terms.
    // The legacy map additionally moves x and mixes the stored v, not U.
    double outer(std::vector<State>& z) const {
        double D=0;
        for(auto &r:row) {
            CHECK(r.leak>=0 && r.leak*r.n<=1);
            double q=0,v=0,total=0;
            for(int j=0;j<r.n;++j) {
                int i=r.start+j; auto &w=wave[i];
                total+=w.m;
                q+=z[i].x; v+=split?w.m*z[i].u:z[i].u+w.ratio()*z[i].x;
            }
            for(int j=0;j<r.n;++j) {
                int i=r.start+j; auto &w=wave[i];
                auto &s=z[i]; double e=w.energy(s);
                if(split) s.u=w.loss*(s.u-r.leak*r.n*v/total);
                else {
                    s.u=w.loss*(s.u-r.leak*(v-w.ratio()*q));
                    s.x=w.loss*(s.x-r.leak*q);
                }
                D+=e-w.energy(s);
            }
        }
        return D;
    }
    double position(const std::vector<State>& z) const {
        double y=0;
        for(size_t i=0;i<wave.size();++i) y+=wave[i].p*wave[i].weight*z[i].x;
        return y;
    }
    double predict(double f) {
        for(size_t i=0;i<wave.size();++i) end[i]=wave[i].center(pre[i],f);
        outer(end);
        return position(end);
    }
};
struct Stats59 {
    double force=0,vel=0,pos=0,compression=0,momentum=0,maxRise=0,minLoss=0;
    double pre=0,post=0,wire=0,felt=0,shift=0,closure=0,exact=0;
    double allocated=0,removed=0,lastEnergy=0;
    int active=0;
    void add(double &m,double x) {CHECK(std::isfinite(x)); m=std::max(m,std::abs(x));}
    void report(int key) {
        std::printf("key=%d E_in=%.9g E_removed=%.9g E_final=%.9g pre=%.9g wire=%.9g post=%.9g felt=%.9g shift=%.9g dE_rel=%.4g oracle_rel=%.4g maxRise_J=%.4g minLoss=%.4g F_N=%.5g x=%.5g u=%.5g d_m=%.5g dP=%.5g active=%d\n",
            key,allocated,removed,lastEnergy,pre,wire,post,felt,shift,closure/allocated,exact/allocated,
            maxRise,minLoss,force,pos,vel,compression,momentum,active);
    }
};

static double elastic59(const Key& k,double x,double y) {
    if(std::abs(x-y)<1e-11) return std::min(950.,k.stiffnessN*std::pow(std::max(0.,500*(x+y)),double(k.felt.power)));
    return (potential(k,y)-potential(k,x))/(y-x);
}
static void predict59(Key& k, Bank59& b, Stats59& s, float damper,int type) {
    const double dt=k.dt, M=k.felt.mass, h=k.xh, v=k.vh;
    const bool impact=k.contact>0;
    b.start(k,damper,type);
    const double d=impact?h-b.position(b.init):k.compression;
    double original=.5*M*v*v+b.energy(k)+potential(k,k.compression);
    double before=.5*M*v*v+b.energy(k)+potential(k,d);
    b.pre=b.init;
    double first=split?b.outer(b.pre):0;
    double free=h+dt*v-b.predict(0), C=free-(h+dt*v-.5*dt*dt/M-b.predict(1));
    CHECK(C>0 && std::isfinite(C));
    auto F=[&](double f) {
        double y=free-C*f;
        return std::min(950.,elastic59(k,d,y)*std::clamp(1+k.felt.hysteresis*(y-d)/dt,.18,1.9));
    };
    double f=0;
    if(impact && F(0)>0) {
        double lo=0,hi=950;
        for(int i=0;i<54;++i) {
            f=.5*(lo+hi);
            if(F(f)>f) lo=f; else hi=f;
        }
        ++s.active;
    }
    double wire=0;
    for(size_t i=0;i<b.wave.size();++i) {
        auto &w=b.wave[i]; b.end[i]=w.center(b.pre[i],f);
        wire+=w.wire(b.pre[i],f);
    }
    double q=b.position(b.end);
    double last=b.outer(b.end), shift=f*(q-b.position(b.end));
    double y=impact?free-C*f:d;
    double felt=(f-elastic59(k,d,y))*(y-d);
    double after=.5*M*sq(v-dt*f/M)+potential(k,y);
    for(size_t i=0;i<b.wave.size();++i) after+=b.wave[i].energy(b.end[i]);
    const double losses=first+wire+last+felt-shift;
    s.pre+=first; s.wire+=wire; s.post+=last; s.felt+=felt; s.shift+=shift;
    s.minLoss=std::min({s.minLoss,first,last,wire,felt});
    s.exact+=after-before+losses;
    const double actual=advance(k,damper,type);
    double observed=.5*M*sq(k.vh)+b.energy(k)+potential(k,k.compression);
    s.lastEnergy=observed;
    s.closure+=observed-original+losses;
    s.maxRise=std::max(s.maxRise,observed-original);
    s.add(s.force,f-actual);
    s.add(s.momentum,M*(k.vh-v)+dt*actual);
    s.add(s.compression,k.compression-y);
    for(size_t i=0;i<b.wave.size();++i) {
        State out=b.wave[i].read(k);
        s.add(s.pos,b.end[i].x-out.x);
        s.add(s.vel,b.end[i].u-out.u);
    }
}
static void verify59(int midi) {
    Key k{}; Damper d{}; k.damperState=&d; k.init(midi,48000);
    Bank59 bank(k); Stats59 s;
    for(int i=0;i<480;++i) {
        if(i==0 || i==24 || i==240) {
            if(i) s.removed+=.5*k.felt.mass*sq(k.vh)+potential(k,k.compression);
            k.strike(i==0?111:i==24?35:84,i==24?.8f:0.f,1);
            s.allocated+=.5*k.felt.mass*sq(k.vh);
        }
        int type=i<24?1:i<240?0:2;
        k.pedalLoss=type?0:.001f;
        k.slideLoss=type?0:.0007f;
        float loss=type==2?0:k.pedalLoss+k.extraLoss;
        predict59(k,bank,s,loss,type);
        k.extraLoss*=k.lossRetention;
    }
    s.report(midi);
    double direct=s.lastEnergy-s.allocated+s.removed+s.pre+s.wire+s.post+s.felt-s.shift;
    CHECK(std::abs(s.closure-direct)<1e-11 && s.active>0);
    CHECK(std::abs(s.exact/s.allocated)<1e-8);
    CHECK(s.compression<1e-8 && s.force<.01 && s.vel<.001 && s.pos<.001);
    if(split) CHECK(std::abs(s.closure/s.allocated)<1e-4 && s.minLoss>=-1e-14 && s.shift==0);
}
