#![deny(unsafe_op_in_unsafe_fn)]

use core::ptr;
use core::slice;
use sha3::{Digest, Sha3_256};

const DIGEST_BYTES: usize = 32;
const OUTPUT_BYTES: usize = DIGEST_BYTES * 3;
const MAX_BUFFER_BYTES: usize = 1_000_000;

/// Allocate a byte buffer for the JavaScript WebAssembly wrapper.
///
/// The returned pointer must be released once with `trion_dealloc(ptr, len)`.
#[no_mangle]
pub extern "C" fn trion_alloc(len: usize) -> *mut u8 {
    if len == 0 || len > MAX_BUFFER_BYTES {
        return ptr::null_mut();
    }
    let boxed = vec![0_u8; len].into_boxed_slice();
    Box::into_raw(boxed) as *mut u8
}

/// Release a buffer returned by `trion_alloc`.
///
/// # Safety
/// `buffer` must be a non-null pointer returned by `trion_alloc`, and `len`
/// must be exactly the length originally passed to `trion_alloc`.
#[no_mangle]
pub unsafe extern "C" fn trion_dealloc(buffer: *mut u8, len: usize) {
    if buffer.is_null() || len == 0 || len > MAX_BUFFER_BYTES {
        return;
    }
    let slice_ptr = ptr::slice_from_raw_parts_mut(buffer, len);
    // SAFETY: the JavaScript wrapper returns the exact pointer/length pair
    // previously allocated by trion_alloc.
    drop(unsafe { Box::from_raw(slice_ptr) });
}

/// Produce the TRION complementary-strand byte layout:
/// sense || antisense || payload_hash, each 32 bytes.
///
/// # Safety
/// `input` must point to `input_len` readable bytes and `output` must point to
/// at least 96 writable bytes. The WebAssembly SDK and the native Python bridge
/// allocate both buffers and validate sizes before calling this function.
#[no_mangle]
pub unsafe extern "C" fn trion_complementary_strands(
    input: *const u8,
    input_len: usize,
    output: *mut u8,
) -> i32 {
    if input.is_null() || output.is_null() || input_len > MAX_BUFFER_BYTES {
        return -1;
    }

    // SAFETY: pointers and byte lengths are validated by the TypeScript wrapper;
    // the caller contract above requires valid Wasm linear-memory ranges.
    let input_bytes = unsafe { slice::from_raw_parts(input, input_len) };
    // SAFETY: output points at a 96-byte allocation made by the wrapper.
    let output_bytes = unsafe { slice::from_raw_parts_mut(output, OUTPUT_BYTES) };
    let strands = complementary_strands(input_bytes);
    output_bytes.copy_from_slice(&strands);
    0
}

const MAX_FEATURES: usize = 4096;

/// L1.1 helper: normalized Shannon entropy over non-negative weights.
///
/// # Safety
/// `values` must point to `count` readable f64 values and `output` must point
/// to one writable f64. Returns -1 for invalid input.
#[no_mangle]
pub unsafe extern "C" fn trion_shannon_entropy(
    values: *const f64,
    count: usize,
    normalized: i32,
    output: *mut f64,
) -> i32 {
    if values.is_null() || output.is_null() || count == 0 || count > MAX_FEATURES {
        return -1;
    }
    // SAFETY: the caller contract above requires `count` readable f64 values.
    let slice = unsafe { slice::from_raw_parts(values, count) };
    match shannon_entropy(slice, normalized != 0) {
        Some(value) => {
            // SAFETY: output points to one writable f64 per the caller contract.
            unsafe {
                *output = value;
            }
            0
        }
        None => -1,
    }
}

fn shannon_entropy(values: &[f64], normalize: bool) -> Option<f64> {
    let mut total = 0.0_f64;
    for &value in values {
        if !value.is_finite() || value < 0.0 {
            return None;
        }
        total += value;
    }
    let entropy = if total > 0.0 {
        let mut sum = 0.0_f64;
        for &value in values {
            if value > 0.0 {
                let probability = value / total;
                sum -= probability * probability.log2();
            }
        }
        sum
    } else {
        0.0
    };
    let max_entropy = if values.len() > 1 {
        (values.len() as f64).log2()
    } else {
        0.0
    };
    if normalize {
        Some(if max_entropy > 0.0 {
            entropy / max_entropy
        } else {
            0.0
        })
    } else {
        Some(entropy)
    }
}

/// L1.1 physical richness: mean of weighted normalized feature entropies.
///
/// # Safety
/// `features` must point to `count` readable f64 values in [0, 1]. `weights`
/// is either null (unit weights) or points to `count` readable non-negative
/// f64 values. `output` must point to one writable f64. Returns -1 on invalid
/// input.
#[no_mangle]
pub unsafe extern "C" fn trion_physical_richness(
    features: *const f64,
    weights: *const f64,
    count: usize,
    output: *mut f64,
) -> i32 {
    if features.is_null() || output.is_null() || count == 0 || count > MAX_FEATURES {
        return -1;
    }
    // SAFETY: the caller contract above requires `count` readable f64 values.
    let feature_slice = unsafe { slice::from_raw_parts(features, count) };
    let weight_vec = if weights.is_null() {
        None
    } else {
        // SAFETY: the caller contract above requires `count` readable weights.
        Some(unsafe { slice::from_raw_parts(weights, count) }.to_vec())
    };
    match physical_richness(feature_slice, weight_vec.as_deref()) {
        Some(value) => {
            // SAFETY: output points to one writable f64 per the caller contract.
            unsafe {
                *output = value;
            }
            0
        }
        None => -1,
    }
}

fn physical_richness(features: &[f64], weights: Option<&[f64]>) -> Option<f64> {
    let mut total = 0.0_f64;
    for (index, &feature) in features.iter().enumerate() {
        if !feature.is_finite() || !(0.0..=1.0).contains(&feature) {
            return None;
        }
        let weight = match weights {
            Some(values) => {
                let value = values[index];
                if !value.is_finite() || value < 0.0 {
                    return None;
                }
                value
            }
            None => 1.0,
        };
        total += feature * weight;
    }
    Some(total / features.len() as f64)
}

fn complementary_strands(input: &[u8]) -> [u8; OUTPUT_BYTES] {
    let mut sense_hasher = Sha3_256::new();
    sense_hasher.update(input);
    sense_hasher.update([0x00]);
    let sense = sense_hasher.finalize();

    let mut antisense_hasher = Sha3_256::new();
    antisense_hasher.update(input);
    antisense_hasher.update([0xff]);
    let antisense_raw = antisense_hasher.finalize();

    let payload_hash = Sha3_256::digest(input);
    let mut output = [0_u8; OUTPUT_BYTES];
    output[..DIGEST_BYTES].copy_from_slice(&sense);
    for index in 0..DIGEST_BYTES {
        output[DIGEST_BYTES + index] = antisense_raw[index] ^ !sense[index];
    }
    output[DIGEST_BYTES * 2..].copy_from_slice(&payload_hash);
    output
}

#[cfg(test)]
mod tests {
    use super::{complementary_strands, DIGEST_BYTES};
    use sha3::{Digest, Sha3_256};

    #[test]
    fn matches_sha3_256_known_answer() {
        let digest = Sha3_256::digest(b"abc");
        let expected = [
            0x3a, 0x98, 0x5d, 0xa7, 0x4f, 0xe2, 0x25, 0xb2, 0x04, 0x5c, 0x17, 0x2d, 0x6b, 0xd3,
            0x90, 0xbd, 0x85, 0x5f, 0x08, 0x6e, 0x3e, 0x9d, 0x52, 0x5b, 0x46, 0xbf, 0xe2, 0x45,
            0x11, 0x43, 0x15, 0x32,
        ];
        assert_eq!(digest.as_slice(), expected);
    }

    #[test]
    fn returns_three_stable_sha3_digests_for_the_protocol_payload() {
        let payload = br#"{"a":1,"b":"x"}"#;
        let result = complementary_strands(payload);
        assert_eq!(
            &result[DIGEST_BYTES * 2..],
            Sha3_256::digest(payload).as_slice()
        );
        let expected_sense = Sha3_256::digest([payload.as_slice(), &[0x00]].concat());
        assert_eq!(&result[..DIGEST_BYTES], expected_sense.as_slice());
        let expected_raw_antisense = Sha3_256::digest([payload.as_slice(), &[0xff]].concat());
        for index in 0..DIGEST_BYTES {
            assert_eq!(
                result[DIGEST_BYTES + index],
                expected_raw_antisense[index] ^ !expected_sense[index]
            );
        }
    }

    #[test]
    fn shannon_entropy_matches_python_golden_vectors() {
        assert!((super::shannon_entropy(&[1.0, 1.0, 1.0, 1.0], true).unwrap() - 1.0).abs() < 1e-12);
        assert!((super::shannon_entropy(&[1.0, 0.0, 0.0, 0.0], true).unwrap()).abs() < 1e-12);
        assert!(super::shannon_entropy(&[], true).is_some());
        let unnormalized = super::shannon_entropy(&[1.0, 2.0, 3.0, 4.0], false).unwrap();
        let expected = -(1.0 / 10.0 * (0.1_f64).log2()
            + 0.2 * (0.2_f64).log2()
            + 0.3 * (0.3_f64).log2()
            + 0.4 * (0.4_f64).log2());
        assert!((unnormalized - expected).abs() < 1e-12);
        let normalized = super::shannon_entropy(&[1.0, 2.0, 3.0, 4.0], true).unwrap();
        assert!((normalized - expected / 2.0).abs() < 1e-12);
        assert!(super::shannon_entropy(&[1.0, f64::NAN], true).is_none());
        assert!(super::shannon_entropy(&[-1.0, 2.0], true).is_none());
    }

    #[test]
    fn physical_richness_matches_python_golden_vectors() {
        let features = [0.2, 0.4, 0.8];
        let weights = [1.0, 1.0, 2.0];
        let weighted = super::physical_richness(&features, Some(&weights)).unwrap();
        assert!((weighted - (0.2 + 0.4 + 1.6) / 3.0).abs() < 1e-12);
        let plain = super::physical_richness(&features, None).unwrap();
        assert!((plain - (0.2 + 0.4 + 0.8) / 3.0).abs() < 1e-12);
        assert!(super::physical_richness(&[1.2], None).is_none());
        assert!(super::physical_richness(&[0.5], Some(&[-1.0])).is_none());
        let mut output = 0.0_f64;
        let status = unsafe {
            super::trion_physical_richness(
                features.as_ptr(),
                core::ptr::null(),
                features.len(),
                &mut output,
            )
        };
        assert_eq!(status, 0);
        assert!((output - plain).abs() < 1e-12);
        let rejected = unsafe {
            super::trion_physical_richness(core::ptr::null(), core::ptr::null(), 1, &mut output)
        };
        assert_eq!(rejected, -1);
    }

    #[test]
    fn native_c_abi_matches_the_protocol_layout_and_rejects_invalid_ranges() {
        let payload = br#"{"a":1,"b":"x"}"#;
        let mut output = [0_u8; super::OUTPUT_BYTES];
        // SAFETY: both pointers refer to valid buffers of the lengths required by the C ABI.
        let status = unsafe {
            super::trion_complementary_strands(payload.as_ptr(), payload.len(), output.as_mut_ptr())
        };
        assert_eq!(status, 0);
        assert_eq!(output, complementary_strands(payload));

        // Invalid null pointers and oversized lengths are rejected before dereferencing.
        let null_input = unsafe {
            super::trion_complementary_strands(core::ptr::null(), 0, output.as_mut_ptr())
        };
        let oversized = unsafe {
            super::trion_complementary_strands(
                payload.as_ptr(),
                super::MAX_BUFFER_BYTES + 1,
                output.as_mut_ptr(),
            )
        };
        assert_eq!(null_input, -1);
        assert_eq!(oversized, -1);
    }
}
