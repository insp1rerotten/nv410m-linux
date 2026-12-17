/* SPDX-License-Identifier: MIT */
/* Use the real Nouveau UAPI and cache helpers; emulate only kernel primitives. */
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <drm/nouveau_drm.h>

#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define u64_to_user_ptr(x) ((void *)(uintptr_t)(x))
struct nouveau_abi16 { struct nv410m_scratch *scratch; };
static int fail_alloc, allocations;
#define kmalloc(size, flags) (fail_alloc ? NULL : (allocations++, malloc(size)))
static size_t copy_from_user(void *dst, const void *src, size_t n)
{
	if (!src)
		return n;
	memcpy(dst, src, n);
	return 0;
}
#include "nv410m_scratch.h"

int main(void)
{
	struct nouveau_abi16 a = {0}, b = {0};
	struct drm_nouveau_gem_pushbuf_push push[8] = {0};
	struct drm_nouveau_gem_pushbuf_bo bo[96] = {0};
	struct drm_nouveau_gem_pushbuf req = {
		.nr_push = ARRAY_SIZE(push), .push = (uintptr_t)push,
		.nr_buffers = ARRAY_SIZE(bo), .buffers = (uintptr_t)bo,
	};
	struct nv410m_scratch *s;

	fail_alloc = 1;
	assert(!nv410m_get_scratch(&a, &req));
	fail_alloc = 0;
	s = nv410m_get_scratch(&a, &req);
	assert(s && nv410m_get_scratch(&b, &req) && b.scratch != s);
	for (int i = 0; i < 10000; ++i) {
		push[7].offset = i;
		bo[95].handle = 2 * i;
		assert(nv410m_get_scratch(&a, &req) == s);
		assert(!nv410m_copy_submit(s, &req));
		assert(!memcmp(s->push, push, sizeof(push)));
		assert(!memcmp(s->bo, bo, sizeof(bo)));
	}
	assert(allocations == 2);
	req.nr_push++;
	assert(!nv410m_get_scratch(&a, &req));
	req.nr_push = 1;
	req.nr_buffers++;
	assert(!nv410m_get_scratch(&a, &req));
	req.nr_buffers = 0;
	assert(!nv410m_get_scratch(&a, &req));
	req.nr_buffers = 1;
	req.buffers = 0;
	assert(nv410m_copy_submit(s, &req) == -EFAULT);
	req.buffers = (uintptr_t)bo;
	req.push = 0;
	assert(nv410m_copy_submit(s, &req) == -EFAULT);
	req.push = (uintptr_t)push;
	bo[0].handle = 123;
	assert(!nv410m_copy_submit(s, &req) && s->bo[0].handle == 123);
	free(s);
	free(b.scratch);
	return 0;
}
