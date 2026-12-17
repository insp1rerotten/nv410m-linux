/* SPDX-License-Identifier: MIT */
#ifndef NV410M_SCRATCH_H
#define NV410M_SCRATCH_H

/* Transient CPU descriptors only. No GEM handles, addresses or validation
 * results are trusted across ioctls. The client mutex spans get through put.
 */
struct nv410m_scratch {
	struct drm_nouveau_gem_pushbuf_push push[8];
	struct drm_nouveau_gem_pushbuf_bo bo[96];
};
static_assert(sizeof(struct nv410m_scratch) <= 4096);

static inline struct nv410m_scratch *
nv410m_get_scratch(struct nouveau_abi16 *client,
		   const struct drm_nouveau_gem_pushbuf *req)
{
	struct nv410m_scratch *s = client->scratch;

	if (req->nr_push > ARRAY_SIZE(s->push) || !req->nr_buffers ||
	    req->nr_buffers > ARRAY_SIZE(s->bo))
		return NULL;

	if (!s)
		client->scratch = s = kmalloc(sizeof(*s), GFP_KERNEL_ACCOUNT |
					      __GFP_NORETRY | __GFP_NOWARN);
	return s;
}

static inline int
nv410m_copy_submit(struct nv410m_scratch *s,
		   const struct drm_nouveau_gem_pushbuf *req)
{
	if (copy_from_user(s->push, u64_to_user_ptr(req->push),
			   req->nr_push * sizeof(*s->push)) ||
	    copy_from_user(s->bo, u64_to_user_ptr(req->buffers),
			   req->nr_buffers * sizeof(*s->bo)))
		return -EFAULT;
	return 0;
}

#endif
