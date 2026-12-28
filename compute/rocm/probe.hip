#include <hip/hip_runtime.h>
#ifndef __HIP_PLATFORM_AMD__
#error "ROCm probe requires native AMD HIP"
#endif
#include "probe.hpp"

__global__ void affine(uint32_t *data, unsigned n) {
    unsigned i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < n)
        data[i] = 3u * data[i] + 7u;
}
static void check(hipError_t status) {
    if (status != hipSuccess)
        throw std::runtime_error(hipGetErrorString(status));
}
static void dispatch(probe::Words &data, probe::json &receipt) {
    int devices = 0;
    auto status = hipGetDeviceCount(&devices);
    if (status == hipErrorNoDevice || (status == hipSuccess && !devices)) {
        receipt["status"] = "unavailable";
        throw std::runtime_error("no device detected");
    }
    check(status);
    check(hipSetDevice(0));
    hipDeviceProp_t info{};
    check(hipGetDeviceProperties(&info, 0));
    receipt["device"] = info.name;
    receipt["architecture"] = info.gcnArchName;
    int driver = 0, runtime = 0;
    check(hipDriverGetVersion(&driver));
    check(hipRuntimeGetVersion(&runtime));
    receipt["sdk"] = HIP_VERSION;
    receipt["compiler"] = __clang_version__;
    receipt["driver"] = driver;
    receipt["runtime"] = runtime;
    uint32_t *buffer = nullptr;
    check(hipMalloc(reinterpret_cast<void **>(&buffer), sizeof(data)));
    check(hipMemcpy(buffer, data.data(), sizeof(data), hipMemcpyHostToDevice));
    affine<<<probe::groups, probe::width>>>(buffer, probe::count);
    check(hipGetLastError());
    check(hipDeviceSynchronize());
    check(hipMemcpy(data.data(), buffer, sizeof(data), hipMemcpyDeviceToHost));
    check(hipFree(buffer));
}
int main() { return probe::run("rocm", dispatch); }
