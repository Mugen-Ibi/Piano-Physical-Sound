// States outside contact keep their last (usually negative) compression and
// terminal hammer velocity in the account until the next external reset.
static void fixed59(int rate) {
    int hits=0, nohit=0, clipped=0, underLoad=0, rises=0, reentries=0;
    double maxRise=0,positive=0,maxF=0,minC=1,maxRatio=0, minD=0;
    int worst=0, at=0;
    for(int m=21;m<=108;++m) {
        Key k{}; Damper d{}; k.damperState=&d; k.init(m,float(rate)); Bank59 b(k);
        k.strike(64,0,1); k.pendingAxial=k.vh=0;
        for(int n=0;n<32;++n) {
            CHECK(advance(k,0)==0 && b.energy(k)==0 && k.compression==0 && k.vh==0);
        }
        k.reset();
        double start=0; bool ever=false,prev=false;
        for(int n=0;n<rate*130/1000;++n) {
            bool launch=n==0 || n==rate/800 || n==rate*18/1000 || n==rate*74/1000;
            if(launch) {
                if(n && !ever) ++nohit;
                if(prev) ++underLoad;
                ever=prev=false;
                bool weak=n==rate/800;
                k.strike(n==0?127:weak?12:n==rate*18/1000?85:48,weak?1.f:0.f,1);
                start=b.energy(k)+.5*k.felt.mass*sq(k.vh);
            }
            const bool stress=n>=rate/800 && n<rate*18/1000;
            k.pedalLoss=stress?.001f:0;
            k.slideLoss=stress?.0007f:0;
            const int type=stress?0:n<rate*74/1000?1:2;
            const float damper=type==2?0:k.extraLoss+k.pedalLoss;
            const double before=b.energy(k)+.5*k.felt.mass*sq(k.vh)+potential(k,k.compression);
            const double old=k.compression;
            const bool impact=k.contact>0;
            double f=advance(k,damper,type);
            if(impact) {
                CHECK(k.compliance>0 && std::isfinite(k.compliance));
                minC=std::min(minC,double(k.compliance));
            }
            k.extraLoss*=k.lossRetention;
            if(f>0 && !prev) {++hits; if(ever) ++reentries; ever=true;}
            prev=f>0;
            if(impact && !k.contact && (prev || k.compression>0)) ++clipped;
            maxF=std::max(f,maxF);
            double now=b.energy(k)+.5*k.felt.mass*sq(k.vh)+potential(k,k.compression);
            CHECK(std::isfinite(now));
            minD=std::min(minD,(f-elastic59(k,old,k.compression))*(k.compression-old));
            if(now>before) {
                ++rises; positive+=now-before;
                if(now-before>maxRise) {maxRise=now-before; worst=m; at=n;}
            }
            maxRatio=std::max(maxRatio,now/start);
        }
        if(!ever) ++nohit;
    }
    std::printf("rate=%d strikes=352 episodes=%d returns=%d silent=%d replacedUnderLoad=%d clipped=%d maxF=%.7g minC=%.7g rises=%d maxRise_J=%.9g worst=%d/%d sumPos=%.6g maxE_by_Estart=%.10g minActualD_J=%.6g\n",
        rate,hits,reentries,nohit,underLoad,clipped,maxF,minC,rises,maxRise,worst,at,positive,maxRatio,minD);
    CHECK(clipped==0 && nohit==0 && underLoad>0);
}
