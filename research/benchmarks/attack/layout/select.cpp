#include "physics/strings.h"
namespace piano::physics {
std::unique_ptr<Strings> makeSSE_A(int);
std::unique_ptr<Strings> makeSSE_B(int);
volatile unsigned char layout_selection = CHOICE;
std::unique_ptr<Strings> makeSSE(int rate) {
    return layout_selection == 1 ? makeSSE_A(rate) : makeSSE_B(rate);
}
}
