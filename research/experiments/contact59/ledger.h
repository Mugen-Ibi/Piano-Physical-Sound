// Diagnostic only. Infer the generator from the rounded free rotation.
// Integrate modal loss independently at Gauss nodes, evaluate the post-map
// using the engine's actual stored endpoint (including its float rounding).
static void ledger(int midi, float soft) {
    Key k{}; Damper d{}; k.damperState=&d; k.init(midi,48000);
    k.strike(111,soft,1);
    const double e0=.5*k.felt.mass*sq(k.vh);
    const Felt59 law({0,0,0,k.dt,k.stiffnessN,k.felt.power,k.felt.hysteresis});
    double modes=0, wire=0, post=0, shift=0, felt=0, applied=0, minPost=0;
    constexpr double node[]={.1834346424956498,.525532409916329,.7966664774136267,.9602898564975363};
    constexpr double weight[]={.362683783378362,.3137066458778873,.2223810344533745,.1012285362903763};
    while(k.contact) {
        k.pedalLoss=soft*.001f; k.slideLoss=soft*.0007f;
        const Key prev=k;
        const double f=advance(k,k.pedalLoss+k.extraLoss);
        k.extraLoss*=k.lossRetention;
        const double x=prev.compression, y=k.compression;
        const double diss=(law.load<true>(x,y,k.dt)-law.secant(x,y))*(y-x);
        REQUIRE(diss>=0);
        felt+=diss;
        applied+=(f-law.secant(x,y))*(y-x);
        double stepLoss=0;
        auto lane=[&](double x0,double v0,double x1,double v1,double c,double s,
                      double proj,double impulse,double gain) {
            if(proj==0 || impulse==0) return;
            const double w=std::atan2(s,c), a=-std::log(std::hypot(c,s)), M=proj*w/impulse;
            REQUIRE(M>0);
            const double b=impulse*f*gain;
            auto u=hold59(w,a,b);
            const double xt=c*x0+s*v0+u.x, vt=c*v0-s*x0+u.v;
            modes+=.5*M*(x1*x1+v1*v1-x0*x0-v0*v0);
            stepLoss+=.5*M*(xt*xt+vt*vt-x1*x1-v1*v1);
            shift+=f*gain*proj*(xt-x1);
            for(int j=0;j<4;++j) for(int sign:{-1,1}) {
                const double t=.5*(1+sign*node[j]), da=.5*weight[j]*a;
                const double C=std::exp(-a*t)*std::cos(w*t), S=std::exp(-a*t)*std::sin(w*t);
                auto z=hold59(w*t,a*t,b*t);
                const double X=C*x0+S*v0+z.x, V=C*v0-S*x0+z.v;
                wire+=da*M*(X*X+V*V);
                shift+=da*f*gain*proj*X;
            }
        };
        for(int i=0;i<k.count;++i) for(int l=0;l<lanes;++l) {
            auto g=[&](V v) {return simd::get(v,l);};
            const Group &p=prev.g[i], &z=k.g[i];
            for(int j=0;j<k.strings;++j)
                lane(g(p.x[j]),g(p.v[j]),g(z.x[j]),g(z.v[j]),g(z.c[j]),g(z.s[j]),
                     g(z.shape),g(z.impulse),k.contactWeight[j]);
            lane(g(p.hx),g(p.hv),g(z.hx),g(z.hv),g(z.hc),g(z.hs),g(z.hProjection),g(z.impulse),1);
        }
        if(k.bPickup!=0) lane(prev.bx,prev.bv,k.bx,k.bv,k.bc,k.bs,k.bShape,simd::get(k.g[0].impulse,0),1);
        post+=stepLoss;
        minPost=std::min(minPost,stepLoss);
    }
    const double hammer=.5*k.felt.mass*sq(k.vh);
    const double balance=(hammer+modes+law.potential(k.compression)+felt+wire+post-shift-e0)/e0;
    std::printf("ledger %d soft=%.0f E0=%.6g H=%.7g modes=%.7g felt=%.7g wire=%.7g post=%.7g shift=%.7g minpost=%.3g residual=%.4g realized=%.4g\n",
            midi,soft,e0,hammer/e0,modes/e0,felt/e0,wire/e0,post/e0,shift/e0,minPost/e0,balance,balance+(applied-felt)/e0);
    REQUIRE(std::isfinite(balance));
}
