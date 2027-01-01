#ifndef BIOSPHERE_ANALYSIS_H
#define BIOSPHERE_ANALYSIS_H

#ifdef __cplusplus
extern "C" {
#endif

#if defined(_WIN32)
#ifdef biosphere_analysis_EXPORTS
#define BIOSPHERE_ANALYSIS_API __declspec(dllexport)
#else
#define BIOSPHERE_ANALYSIS_API __declspec(dllimport)
#endif
#else
#define BIOSPHERE_ANALYSIS_API __attribute__((visibility("default")))
#endif

// Windows paths use UTF-8. POSIX paths use native filesystem bytes.
// Read one immutable observations.v1 page from ROOT/segments using its
// JSON descriptor. Zero means success and *output contains a JSON array.
// On error *output contains diagnostic text, or NULL on allocation failure.
// Release either string with biosphere_analysis_free_v1.
BIOSPHERE_ANALYSIS_API
int biosphere_read_segment_v1(const char *root, const char *descriptor, const char **output);
BIOSPHERE_ANALYSIS_API
void biosphere_analysis_free_v1(const char *output);

#undef BIOSPHERE_ANALYSIS_API
#ifdef __cplusplus
}
#endif

#endif
