#include "study.h"
#include "parameters/felt.h"
#include "parameters/keyboard.h"
#include "dynamics.cpp"
int variant;
int main(int argc,char** argv) {
 variant=std::atoi(argv[1]);
 return check(argc-1,argv+1);
}
