#pragma once
#include "parameters/touch.h"
extern int variant;
namespace piano::physics {
struct Trial {float pressure, speed;};
static inline Trial study(const std::array<float,128>& speeds, float v, float soft, int k) {
    const float cmd=launchPressure(v);
    const float initial=launchSpeed(speeds,v,0.f,cmd);
    const float M=11.f-7.5f*((k-21)/87.f);
    const float q2=2.f*9.80665f*.002f*(M+1.5f)/(M+1.f);
    const float z=std::max(0.f,1-initial*initial/q2);
    const float h=(variant>=1 && variant<=4)? initial*std::sqrt(1+1.5f*z*z):initial;
    const float p=h*h/(h*h+q2);
    const float pK=(variant==2 || variant==4 || variant==5) ? p : cmd;
    const float pV=(variant==3 || variant==4 || variant==5) ? p : cmd;
    return {pK,h*(1-mix(.12f,.24f,pV)*soft)};
}
}
