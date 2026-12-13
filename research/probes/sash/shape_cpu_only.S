// Apple Silicon caller-side model-roots only (0111). CPU builds still link
// the unused device ABI. No entry may return a value or perform any work.
#if !defined(__APPLE__) || !defined(__aarch64__)
#error "This file is only for the Apple Silicon shape enrollment tool"
#endif
.text
.p2align 2
.macro reject name
.globl _\name
_\name:
    brk #1
.endm
reject copy_uint32_t_vec_from_device_to_host
reject copy_uint32_t_vec_from_host_to_device
reject cuda_alloc_zeroes_uint32_t
reject cuda_free_memory
reject cuda_malloc_uint32_t
reject zk_acc_ao
reject zk_acc_chan
reject zk_acc_deq
reject zk_acc_freivalds
reject zk_acc_grid
reject zk_acc_last
reject zk_acc_residual_stream_bind
reject zk_acc_scan
reject zk_acc_split
reject zk_acc_stage2
reject zk_acc_tok
reject zk_flags_key_tile
reject zk_witness_gen_attnout
reject zk_witness_gen_dequant
reject zk_witness_gen_freivalds
reject zk_witness_gen_key_tile_chan
reject zk_witness_gen_key_tile_grid
reject zk_witness_gen_key_tile_tok
reject zk_witness_gen_pre_table
reject zk_witness_gen_residual_stream
reject zk_witness_gen_sel
reject zk_witness_gen_tables
