#include "study.h"
#include "parameters/felt.h"
#include "parameters/keyboard.h"
#include <iostream>
#include <iomanip>
#include <cmath>
int variant;
int main() {
 using namespace piano::physics;
 std::cout<<std::setprecision(10);
 for(int m:{0,1,2,3,4,5}){
  variant=m;
  double minStep=999,worst=0;
  int failures=0, growing=0, count=0, high=0;
  for(int k=21;k<=108;k++){
   const auto speeds=hammerSpeeds(k);
   const auto felt=hammerDesign(k,(k-21)/87.f,fundamental(k));
   for(int d=60;d<=140;d++)for(int cc:{0,127}){
    float oldU=0,oldH=0,oldK=0;
    for(int v=1;v<=127;v++){
     const float x=(v-64)/63.f;
     const float u=v+(d/100.f-1)*(v-64)*(1-x*x);
     if(!(u>oldU && u>=1 && u<=127))return 2;
     const auto [p,h]=study(speeds,u,cc/127.f,k);
     const float K=felt.stiffness(u,h,1.f,p,cc/127.f,k);
     if(v>1){
      count++;
      if(!(h>oldH))failures++;
      minStep=std::min(minStep,20*std::log10(double(h)/oldH));
      if(k>=84 && u<=76 && cc==127){
       high++;
       double ratio=std::log(double(K)/oldK)/std::log(double(h)/oldH);
       worst=std::min(worst,ratio);
       if(ratio<1-felt.power)growing++;
      }
     }
     oldU=u;oldH=h;oldK=K;
    }
   }
  }
  std::cout<<"{\"mode\":"<<m<<",\"pairs\":"<<count<<",\"launch_inversions\":"<<failures<<",\"min_launch_step_db\":"<<minStep<<",\"high_pairs\":"<<high<<",\"growing_duration\":"<<growing<<",\"min_slope\":"<<worst<<"}\n";
 }
}
