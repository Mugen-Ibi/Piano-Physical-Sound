// Optional, offline, two-input/two-output acoustic radiation solver.
// Coordinates, material assumptions and the stability proof are in docs/plate.md.
#define NOMINMAX
#include <cuda_runtime.h>
#include <windows.h>

#include <algorithm>
#include <chrono>
#include <cmath>
#include <filesystem>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

namespace {
void checked(cudaError_t error, const char* op) {
    if (error != cudaSuccess)
        throw std::runtime_error(std::string(op) + ": " + cudaGetErrorString(error));
}
#define GPU(expr) checked((expr), #expr)
constexpr int width = 160, height = 224, cells = width * height;
constexpr int group = 256, chunk = 512, history = 4096;
constexpr int internal = 960000;
constexpr double h = 0.010, dt = 1.0/internal, duration = .60;
static_assert(width*h > 1.47+5*h && height*h > 2.08+5*h);
static_assert((history & (history-1)) == 0);
constexpr double pi = 3.14159265358979323846;

struct Node {
    int index;
    double x0, xp, xm, y0, yp, ym;
    double ne, nw, se, sw;
    double drag, diffusion;
};
struct Pickup {
    int delay;
    float nearWeight, farWeight;
};
struct Ray {
    Pickup left, right;
};
struct Motion { double2 q, v; };

template<class T>
struct Array {
    T* p = nullptr;
    size_t bytes;
    explicit Array(size_t count) : bytes(count*sizeof(T)) {
        GPU(cudaMalloc(&p, bytes));
        GPU(cudaMemset(p, 0, bytes));
    }
    void upload(const std::vector<T>& v) {
        if (v.size()*sizeof(T) != bytes) throw std::logic_error("Size mismatch");
        GPU(cudaMemcpy(p, v.data(), bytes, cudaMemcpyHostToDevice));
    }
    Array(const Array&) = delete;
    Array& operator=(const Array&) = delete;
    ~Array() { cudaFree(p); }
};

__device__ inline double2 operator+(double2 a,double2 b) { return {a.x+b.x,a.y+b.y}; }
__device__ inline double2 operator-(double2 a,double2 b) { return {a.x-b.x,a.y-b.y}; }
__device__ inline double2 operator*(double a,double2 b) { return {a*b.x,a*b.y}; }

// q is displacement divided by dt. v is the half-step velocity. The two
// components evolve independently with exactly the same stiffness matrix.
__global__ void advance(const Node* __restrict__ nodes, int count,
                        const Motion* __restrict__ old, Motion* __restrict__ next,
                        float2* __restrict__ ring, int frame) {
    int j = blockDim.x * blockIdx.x + threadIdx.x;
    if (j >= count) return;
    Node c = nodes[j];
    const Motion* s = old + c.index;
    double2 q = s->q, v = s->v;
    double2 x = s[-1].q + s[1].q - 2*q;
    double2 y = s[-width].q + s[width].q - 2*q;
    double2 north = s[width].q, south = s[-width].q;
    double2 east = s[1].q, west = s[-1].q;
    double2 twist = c.ne*(s[width+1].q+q-north-east)
                  + c.nw*(s[width-1].q+q-north-west)
                  + c.se*(s[-width+1].q+q-south-east)
                  + c.sw*(s[-width-1].q+q-south-west);
    double2 bend = twist + c.xp*(s[2].q+q-2*east)
                 + c.xm*(s[-2].q+q-2*west) - (2*c.x0)*x
                 + c.yp*(s[2*width].q+q-2*north)
                 + c.ym*(s[-2*width].q+q-2*south) - (2*c.y0)*y;
    double2 lapV = s[-1].v+s[1].v+s[-width].v+s[width].v-4*v;
    v = c.drag*v + c.diffusion*lapV - bend;
    next[c.index] = {q+v, v};
    ring[(frame & (history-1))*count+j] = make_float2(float(v.x),float(v.y));
}

// Rayleigh integral of surface velocity over a baffled plate, with fractional
// time of flight. The pressure derivative is applied at the internal rate.
__device__ inline void gather(float& a, float& b, Pickup r, const float2* ring,
                              int t, int count, int j) {
    float2 u = ring[((t-r.delay)&(history-1))*count+j];
    float2 v = ring[((t-r.delay-1)&(history-1))*count+j];
    a += u.x*r.nearWeight + v.x*r.farWeight;
    b += u.y*r.nearWeight + v.y*r.farWeight;
}
__global__ void radiate(const Ray* rays, int count, const float2* ring,
                        float4* wave, int base) {
    int k = threadIdx.x, t = base+blockIdx.x;
    float4 s = {};
    for (int j=k; j<count; j+=group) {
        Ray ray = rays[j];
        gather(s.x,s.z,ray.left,ring,t,count,j);
        gather(s.y,s.w,ray.right,ring,t,count,j);
    }
    __shared__ float4 sum[group];
    sum[k]=s;
    __syncthreads();
    for (int d=group/2; d>0; d/=2) {
        if (k<d) {
            float4 b=sum[k+d];
            s.x+=b.x; s.y+=b.y; s.z+=b.z; s.w+=b.w;
            sum[k]=s;
        }
        __syncthreads();
    }
    if (k==0) wave[t]=s;
}

double sq(double x) { return x*x; }
double smooth(double x) {
    x=std::clamp(x,0.,1.);
    return x*x*(3-2*x);
}
// A curving long bridge and a shorter, separate bass bridge. The bridge
// contributes to both longitudinal bending stiffness and area density.
double bridge(double x,double y) {
    double b = std::exp(-sq((x-.405-.18*(y-1.35))/.026))
        *smooth((y-1.08)/.09)*smooth((1.84-y)/.09);
    double t = std::exp(-sq((x-1.10+.36*(y-.51)+.11*sq(y-.51))/.032))
        *smooth((y-.20)/.12)*smooth((1.61-y)/.12);
    return b+t;
}
double leftRim(double y) { return .23*smooth((y-1.80)/.28); }
double rightRim(double y) {
    return 1.47-.40*smooth((y-.55)/1.)-.43*smooth((y-1.48)/.60);
}
double thickness(double x,double y) {
    double gap=std::min({x-leftRim(y),rightRim(y)-x,y,2.08-y});
    return .006+.003*smooth(gap/.54);
}
double taper(double x,double y) {
    double t=thickness(x,y)/.008;
    return t*t*t;
}
double stiffY(double x,double y) { return 505.*taper(x,y)+33800.*bridge(x,y); }
double mixed(double x,double y) { return 98.*taper(x,y); }

double rib(double y) {
    double s=0;
    for (int n=0;n<15;++n) {
        double d=(y-.114-.133*n-.008*std::sin(1.94*n))/.014;
        s+=std::exp(-d*d);
    }
    return s;
}
double stiffX(double x,double y) { return 32.*taper(x,y)+21600.*rib(y); }
Pickup pickup(double x, double y, double mx) {
    double distance=std::sqrt(sq(x-mx)+sq(y-.64)+sq(.89));
    double delay=(distance-.70)*internal/343.;
    int i=int(delay);
    if (delay<0 || i+chunk+1>=history) throw std::logic_error("Propagation buffer too small");
    double w=h*h/distance, f=delay-i;
    return {i,float((1-f)*w),float(f*w)};
}

struct Plate {
    std::vector<Node> nodes;
    std::vector<Ray> rays;
    std::vector<Motion> start = std::vector<Motion>(cells);
    Plate() {
        double sumB=0,sumT=0,courant=0,totalMass=0;
        for (int iy=2;iy<height-2;++iy) {
            double y=h*(iy-3);
            for (int ix=2;ix<width-2;++ix) {
                double x=h*(ix-3);
                if (y<=0 || y>=2.08 || x>=rightRim(y) || x<=leftRim(y)) continue;
                double mass=450.*thickness(x,y)+10.6*rib(y)+14.4*bridge(x,y);
                totalMass+=mass*h*h;
                double scale=dt*dt/(mass*sq(h*h));
                double diffusion=2.*dt*.16*3.6/(mass*h*h);
                int j=iy*width+ix;
                Node c{j,scale*stiffX(x,y),scale*stiffX(x+h,y),scale*stiffX(x-h,y),
                       scale*stiffY(x,y),scale*stiffY(x,y+h),scale*stiffY(x,y-h),
                       scale*mixed(x+h*.5,y+h*.5),scale*mixed(x-h*.5,y+h*.5),
                       scale*mixed(x+h*.5,y-h*.5),scale*mixed(x-h*.5,y-h*.5),
                       1.-2.*dt*8.,diffusion};
                // Infinity-norm bound for dt^2 M^-1 K + 2 dt M^-1 C
                double row=4*(2*c.x0+c.xp+c.xm+2*c.y0+c.yp+c.ym+c.ne+c.nw+c.se+c.sw)
                          +2*(1.-c.drag+8*diffusion);
                courant=std::max(courant,row);
                nodes.push_back(c);
                rays.push_back({pickup(x,y,.645),pickup(x,y,.835)});
                double b=std::exp(-.5*(sq((x-.405)/.017)+sq((y-1.35)/.023)));
                double t=std::exp(-.5*(sq((x-1.10)/.016)+sq((y-.51)/.019)));
                sumB+=b; sumT+=t;
                start[j].v={b/mass,t/mass};
            }
        }
        for(auto& s:start) {
            s.v.x/=sumB*h*h; s.v.y/=sumT*h*h;
        }
        std::cout << "cells=" << nodes.size() << " area_m2=" << nodes.size()*h*h
                  << " mass_kg=" << totalMass << " stability_bound=" << courant << " limit=4\n";
        if (!(courant < 4.)) throw std::logic_error("Unstable plate time step");
    }
};

std::vector<float4> simulate(const Plate& p) {
    int count=int(p.nodes.size()), steps=int(duration*internal);
    int rounded=((steps+chunk-1)/chunk)*chunk;
    Array<Node> nodes(count);
    Array<Ray> rays(count);
    Array<Motion> a(cells), b(cells);
    Array<float2> ring(history*count);
    Array<float4> wave(rounded);
    std::cout << "solver_alloc_MiB=" << (nodes.bytes+rays.bytes+a.bytes+b.bytes+ring.bytes+
                                      wave.bytes)/1048576. << "\n";
    nodes.upload(p.nodes); rays.upload(p.rays); a.upload(p.start);
    cudaEvent_t begin,end;
    GPU(cudaEventCreate(&begin)); GPU(cudaEventCreate(&end));
    GPU(cudaEventRecord(begin));
    for(int base=0; base<rounded; base+=chunk) {
        for(int i=base; i<base+chunk; ++i) {
            advance<<<(count+127)/128,128>>>(nodes.p,count,a.p,b.p,ring.p,i);
            std::swap(a.p,b.p);
        }
        radiate<<<chunk,group>>>(rays.p,count,ring.p,wave.p,base);
        GPU(cudaGetLastError());
    }
    GPU(cudaEventRecord(end));
    GPU(cudaEventSynchronize(end));
    float ms;
    GPU(cudaEventElapsedTime(&ms,begin,end));
    GPU(cudaEventDestroy(begin)); GPU(cudaEventDestroy(end));
    std::cout << "GPU_ms=" << ms << " M_cellsteps_per_s=" << double(count)*rounded/(1000.*ms) << "\n";
    std::vector<float4> values(steps);
    GPU(cudaMemcpy(values.data(),wave.p,steps*sizeof(float4),cudaMemcpyDeviceToHost));
    return values;
}

// Windowed-sinc derivative at arbitrary output times. Band-limit before
// decimation so that unresolved ultrasonic plate modes do not fold down.
std::vector<float> decimate(const std::vector<float4>& in,int rate) {
    constexpr int radius=512;
    int frames=int(duration*rate);
    std::vector<float> output(frames*4);
    double fc=2.*pi*9500./internal, norm[2]={};
    double common[4]={}, dc[4]={}, sumTaper=0;
    // First order approximation of finite-baffle front/back cancellation.
    double leak=1.-std::exp(-2.*pi*63./rate);
    for(int n=0;n<frames;++n) {
        double time=double(n)*internal/rate;
        double a[4]={};
        for(int i=std::max(0,int(time)-radius+1);
            i<=std::min(int(in.size())-1,int(time)+radius);++i) {
            double t=time-i;
            double w=.42+.5*std::cos(pi*t/radius)+.08*std::cos(2.*pi*t/radius);
            double g=w*(std::abs(t)<1e-9 ? fc/pi : std::sin(fc*t)/(pi*t));
            const float4 u=in[i],v=i ? in[i-1] : float4{};
            a[0]+=g*(u.x-v.x); a[1]+=g*(u.y-v.y);
            a[2]+=g*(u.z-v.z); a[3]+=g*(u.w-v.w);
        }
        double taper=smooth((frames-1.-n)/(.065*rate));
        sumTaper+=taper*smooth(n/(.020*rate));
        for(int k=0;k<4;++k) {
            common[k]+=leak*(a[k]-common[k]);
            double x=(a[k]-common[k])*taper;
            output[n*4+k]=float(x);
            dc[k]+=x;
        }
    }
    for(int n=0;n<frames;++n) {
        double weight=smooth((frames-1.-n)/(.065*rate))*smooth(n/(.020*rate))/sumTaper;
        for(int k=0;k<4;++k) {
            double u=double(output[4*n+k])-weight*dc[k];
            norm[k/2]+=u*u;
            output[4*n+k]=float(u);
        }
    }
    for (int k=0;k<2;++k) {
        if (!std::isfinite(norm[k]) || norm[k]<1e-24) throw std::runtime_error("Invalid response");
        double gain=std::sqrt(2./norm[k]);
        for(int n=0;n<frames;++n) {
            output[4*n+2*k]*=float(gain);
            output[4*n+2*k+1]*=float(gain);
        }
    }
    return output;
}

// Separate from the solver. Two arrays larger than L2, both reads and writes
// counted, no compression-friendly all-zero source.
__global__ void fill(uint4* x) {
    unsigned i=blockDim.x*blockIdx.x+threadIdx.x;
    x[i]=make_uint4(i*2654435761u,i*12683771u,~i,i^0x9e3779b9u);
}
__global__ void copyStream(const uint4* __restrict__ x,uint4* __restrict__ y) {
    unsigned i=blockDim.x*blockIdx.x+threadIdx.x;
    y[i]=x[i];
}
void bandwidth() {
    constexpr int n=8*1024*1024, runs=128;
    Array<uint4> x(n),y(n);
    fill<<<n/group,group>>>(x.p);
    copyStream<<<n/group,group>>>(x.p,y.p);
    cudaEvent_t begin,end;
    GPU(cudaEventCreate(&begin)); GPU(cudaEventCreate(&end));
    GPU(cudaEventRecord(begin));
    for(int i=0;i<runs;i++) {
        copyStream<<<n/group,group>>>(x.p,y.p);
        std::swap(x.p,y.p);
    }
    GPU(cudaEventRecord(end));
    GPU(cudaEventSynchronize(end));
    float ms;
    GPU(cudaEventElapsedTime(&ms,begin,end));
    GPU(cudaEventDestroy(begin)); GPU(cudaEventDestroy(end));
    std::cout << "stream_copy_GBps=" << runs*2.*x.bytes/(ms*1e6)
              << " stream_copy_ms=" << ms << "\n";
}
void deviceReport(const cudaDeviceProp& dev) {
    int updateBlocks=0, rayBlocks=0;
    GPU(cudaOccupancyMaxActiveBlocksPerMultiprocessor(&updateBlocks,advance,128,0));
    GPU(cudaOccupancyMaxActiveBlocksPerMultiprocessor(&rayBlocks,radiate,group,0));
    std::cout << "compute=" << dev.major << "." << dev.minor
              << " SM_count=" << dev.multiProcessorCount
              << " bus_bits=" << dev.memoryBusWidth
              << " threads_per_SM=" << dev.maxThreadsPerMultiProcessor
              << " advance_max_threads_per_SM=" << 128*updateBlocks
              << " radiate_max_threads_per_SM=" << group*rayBlocks << "\n";
}

// Fail on name collisions even if a second process created the file during
// simulation. No elevated access, output directories or sidecars required.
void writeResponse(const std::filesystem::path& out,const std::vector<float>& result) {
    HANDLE file=CreateFileW(out.c_str(),GENERIC_WRITE,0,nullptr,CREATE_NEW,
                            FILE_ATTRIBUTE_NORMAL,nullptr);
    if (file==INVALID_HANDLE_VALUE)
        throw std::runtime_error("Cannot create new output, Windows error "+std::to_string(GetLastError()));
    DWORD length=DWORD(result.size()*sizeof(float)), written=0;
    bool ok=WriteFile(file,result.data(),length,&written,nullptr) && written==length;
    if (!CloseHandle(file) || !ok)
        throw std::runtime_error("Write failed. The output may be incomplete.");
}
} // namespace

int wmain(int argc,wchar_t** argv) try {
    std::filesystem::path out;
    int rate=48000;
    bool bench=false, rateGiven=false;
    for(int i=1;i<argc;++i) {
        std::wstring arg=argv[i];
        if(arg==L"--out" && i+1<argc && out.empty()) {
            std::wstring value=argv[++i];
            if(value.empty() || value[0]==L'-')
                throw std::invalid_argument("Expected output path after --out");
            out=value;
        } else if(arg==L"--bench" && !bench) bench=true;
        else if(arg==L"--rate" && i+1<argc && !rateGiven) {
            std::wstring s=argv[++i];
            if(s.empty() || s.size()>6 || s.find_first_not_of(L"0123456789")!=std::wstring::npos)
                throw std::invalid_argument("Invalid sample rate");
            rate=std::stoi(s);
            rateGiven=true;
        } else throw std::invalid_argument("Unknown, repeated or incomplete argument");
    }
    if(out.empty() || rate<32000 || rate>192000)
        throw std::invalid_argument("Usage: plate.exe [--bench] --rate 48000 --out plate.bin (32-192 kHz)");
    if(!out.has_filename() || std::filesystem::exists(out) ||
       (out.has_parent_path() && !std::filesystem::is_directory(out.parent_path())))
        throw std::invalid_argument("Specify a new file in an existing directory");
    cudaDeviceProp dev{};
    GPU(cudaSetDevice(0));
    GPU(cudaGetDeviceProperties(&dev,0));
    std::cout << dev.name << " VRAM_MiB=" << dev.totalGlobalMem/1048576 << "\n";
    if(bench) deviceReport(dev);
    auto before=std::chrono::steady_clock::now();
    Plate model;
    auto result=decimate(simulate(model),rate);
    writeResponse(out,result);
    std::chrono::duration<double> wall=std::chrono::steady_clock::now()-before;
    std::cout << "solver_and_output_s=" << wall.count() << "\n";
    std::cout << "frames=" << result.size()/4 << " rate=" << rate << "\n";
    if(bench) bandwidth();
    return 0;
} catch(const std::exception& ex) {
    std::cerr << "plate: " << ex.what() << "\n";
    return 1;
}
