    double pre38{},cs38{},correctionEnergy{},correctionX{},initialErr{};
    int numFix{};
    double physicalPosition() const {
        double p=0;
        for(int i=0;i<count;++i){
            const auto &z=g[i];
            for(int n=0;n<lanes;++n) {
                for (int j=0;j<strings;++j)
                    p+=double(simd::get(z.shape,n))*contactWeight[j]*simd::get(z.x[j],n);
                p+=double(simd::get(z.hProjection,n))*simd::get(z.hx,n);
            }
        }
        return p+double(bShape)*bx;
    }
    double correctPosition(double target) {
        double p=physicalPosition(),r=target-p;
        initialErr=std::abs(r);
        correctionEnergy=correctionX=0;numFix=0;
        if (!review_mode || initialErr<2e-13) return p;
        auto adjust=[&](V& vec,int n,double shape,double weight,double c,double s,double a) {
            double coeff=shape*weight;
            if(coeff==0) return;
            double x=simd::get(vec,n);
            double q=float(x+r/coeff);
            double delta=q-x;
            if (std::abs(delta)>2e-5 || std::abs(r-delta*coeff)>=std::abs(r)) return;
            double mass=std::atan2(s,c)*shape/a;
            correctionEnergy+=.5*mass*(q+x)*delta;
            correctionX=std::max(correctionX,std::abs(delta));
            numFix++;
            simd::set(vec,n,float(q));
            p+=delta*coeff;
            r=target-p;
        };
        for(int k=0;k<count*lanes && k<16 && std::abs(r)>2e-13;++k) {
            auto &z=g[k/lanes]; int n=k%lanes;
            auto at=[&](const V& v){return double(simd::get(v,n));};
            int j=strings-1;
            adjust(z.x[j],n,at(z.shape),contactWeight[j],at(z.c[j]),at(z.s[j]),at(z.impulse));
            if (std::abs(r)>2e-13)
                adjust(z.hx,n,at(z.hProjection),1.,at(z.hc),at(z.hs),at(z.impulse));
        }
        return p;
    }
