#pragma once
#include "parameters/touch.h"
#include "parameters/felt.h"
#include "parameters/keyboard.h"
extern int variant;
namespace piano::physics {
struct Trial {float pressure, speed;};
static inline Trial study(const std::array<float,128>& speeds, float v, float soft, int k) {
    const float cmd=launchPressure(v);
    const float initial=launchSpeed(speeds,v,0.f,cmd);
    const float M=11.f-7.5f*((k-21)/87.f);
    const float q2=2.f*9.80665f*.002f*(M+1.5f)/(M+1.f);
    const float z=std::max(0.f,1-initial*initial/q2);
    const float power=hammerDesign(k,(k-21)/87.f,fundamental(k)).power;
    const float A=3.f*(power-1)/(power+1);
    const float h=variant==6 || variant==7 ? initial*std::sqrt(1+A*z*z) : initial;
    const float p=h*h/(h*h+q2);
    const float pK=(variant==6) ? p : cmd;
    const float pV=(variant==6) ? p : cmd;
    return {pK,h*(1-mix(.12f,.24f,pV)*soft)};
}
}
