#include <cuda_runtime.h>

#include "probe.hpp"

__global__ void affine(uint32_t *data, unsigned n) {
    unsigned i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < n)
        data[i] = 3u * data[i] + 7u;
}
static void check(cudaError_t status) {
    if (status != cudaSuccess)
        throw std::runtime_error(cudaGetErrorString(status));
}
static void dispatch(probe::Words &data, probe::json &receipt) {
    int devices = 0;
    auto status = cudaGetDeviceCount(&devices);
    if (status == cudaErrorNoDevice || (status == cudaSuccess && !devices)) {
        receipt["status"] = "unavailable";
        throw std::runtime_error("no device detected");
    }
    check(status);
    check(cudaSetDevice(0));
    cudaDeviceProp info{};
    check(cudaGetDeviceProperties(&info, 0));
    receipt["device"] = info.name;
    receipt["architecture"] = std::to_string(info.major) + "." + std::to_string(info.minor);
    int driver = 0, runtime = 0;
    check(cudaDriverGetVersion(&driver));
    check(cudaRuntimeGetVersion(&runtime));
    receipt["sdk"] = CUDART_VERSION;
    receipt["compiler"] = std::to_string(__CUDACC_VER_MAJOR__) + "." +
                          std::to_string(__CUDACC_VER_MINOR__) + "." +
                          std::to_string(__CUDACC_VER_BUILD__);
    receipt["driver"] = driver;
    receipt["runtime"] = runtime;
    uint32_t *buffer = nullptr;
    check(cudaMalloc(reinterpret_cast<void **>(&buffer), sizeof(data)));
    check(cudaMemcpy(buffer, data.data(), sizeof(data), cudaMemcpyHostToDevice));
    affine<<<probe::groups, probe::width>>>(buffer, probe::count);
    check(cudaGetLastError());
    check(cudaDeviceSynchronize());
    check(cudaMemcpy(data.data(), buffer, sizeof(data), cudaMemcpyDeviceToHost));
    check(cudaFree(buffer));
}
int main() { return probe::run("cuda", dispatch); }
