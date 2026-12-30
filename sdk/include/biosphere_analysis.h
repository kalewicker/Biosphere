#ifndef BIOSPHERE_ANALYSIS_H
#define BIOSPHERE_ANALYSIS_H

#ifdef __cplusplus
extern "C" {
#endif

// Read one immutable observations.v1 page from ROOT/segments using its
// JSON descriptor. Zero means success and *output contains a JSON array.
// On error *output contains diagnostic text, or NULL on allocation failure.
// Release either string with biosphere_analysis_free_v1.
__attribute__((visibility("default")))
int biosphere_read_segment_v1(const char *root, const char *descriptor, const char **output);
__attribute__((visibility("default")))
void biosphere_analysis_free_v1(const char *output);

#ifdef __cplusplus
}
#endif

#endif
