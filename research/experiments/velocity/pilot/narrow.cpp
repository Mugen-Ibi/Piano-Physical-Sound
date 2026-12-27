#include "study.h"
#include "parameters/felt.h"
#include "parameters/keyboard.h"
#include "dynamics.cpp"
int variant;
int main(int argc,char** argv) {
 using namespace piano::physics;
 const int rate=48000;
 piano::Piano piano(rate);
 std::vector<float> out(19200);
 std::cout<<"mode,k,v,cc,dyn,bri,speed,K,tint,attack,body\n"<<std::setprecision(10);
 for(int j=1;j<argc;j++){
  const int which=std::atoi(argv[j]);
  variant=which%10;
  int batch=which/10;
  for(int dyn: {60,100,140})for(int cc:{0,64,127})for(int bri:{50,100,150}){
    if(batch==0 && (cc!=127||bri!=100))continue;
    if(batch==1 && (cc||dyn!=100||bri!=100))continue;
    if(batch==2 && (cc!=127||bri==100||dyn!=100))continue;
    if(batch==3 && (cc!=127||bri!=50||dyn!=60))continue;
    if(batch==4 && (cc!=64||bri!=100||dyn!=100))continue;
    if(batch==5 && (cc!=127||bri!=100||dyn!=100))continue;
    piano.setParams({1,bri/100.f,1,1,dyn/100.f});
    for(int k=21;k<=108;k++){
     if((batch==0 || batch==2 || batch==4) && k!=84&&k!=86&&k!=87&&k!=88&&k!=90)continue;
     if(batch==3 && (k<60 || k>72))continue;
     const auto speeds=hammerSpeeds(k);
     const auto scale=scaleAt(k);
     const auto felt=hammerDesign(k,scale.t,scale.f);
     for(int v=1;v<=127;v++){
      if((batch==0 || batch==2||batch==4) && v>42)continue;
      if((batch==1 || batch==5) && v!=1 && v!=12 && v!=23 && v!=56 && v!=111 && v!=127)continue;
      if(batch==3 && v>6)continue;
      const float x=(v-64)/63.f;
      float u=v+(dyn/100.f-1)*(v-64)*(1-x*x);
      const auto [p,h]=study(speeds,u,cc/127.f,k);
      const auto [brightness,tint]=voicing(k,u,bri/100.f,cc/127.f,h,felt.power,felt.periodRatio);
      const float K=felt.stiffness(u,h,brightness,p,cc/127.f,k);
      piano.reset(); piano.control(67,cc); piano.noteOn(k,v); piano.render(out.data(),9600);
      double attack=0,body=0;
      for(int i=0;i<19200;i++){
        const double y=out[i];
        if(!std::isfinite(y)||std::abs(y)>.991) return 3;
        (i<1920?attack:body)+=y*y;
      }
      if(!(attack>0&&body>0)) return 4;
      std::cout<<variant<<','<<k<<','<<v<<','<<cc<<','<<dyn<<','<<bri<<','<<h<<','<<K<<','<<1+tint<<','<<10*std::log10(attack/1920)<<','<<10*std::log10(body/17280)<<'\n';
     }
    }
   }
  }
}
