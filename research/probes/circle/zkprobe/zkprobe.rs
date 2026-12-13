//! Decision 0097. Build inside the pinned SASH workspace to share its exact PCS.
//! The proof-only invocation takes caller JSON and proof bytes, never a witness.
use num_traits::Zero;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::io::{Read, Write};
use std::time::Instant;
use stwo::core::channel::{Blake2sM31Channel, Channel};
use stwo::core::fields::m31::P;
use stwo::core::fields::qm31::SecureField;
use stwo::core::pcs::CommitmentSchemeVerifier;
use stwo::core::vcs::blake2_merkle::Blake2sM31MerkleChannel;
use stwo::core::verifier::verify;
use stwo_constraint_framework::preprocessed_columns::PreProcessedColumnId;
use stwo_constraint_framework::{
    EvalAtRow, FrameworkComponent, FrameworkEval, INTERACTION_TRACE_IDX, TraceLocationAllocator,
};
use zk_prover::common::{Eval, Proof, Session, eval_of, twiddles};
use zk_prover::encoding::{is_odd_pattern, m31_of as m, split};
use zk_prover::util::pcs_config;

const LOG: u32 = 10;
const ROWS: usize = 1 << LOG;
const TILE: usize = 32;
const COLS: usize = 64;
const BOUND: i64 = 1 << 25;
const OFFSET: i64 = 1 << 17;
const SLACK: usize = 13;
type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Statement {
    version: String,
    beta: [u8; 32],
    manifest: [u8; 32],
    layer: u8,
    active: usize,
    root: [u8; 32],
    weights: Vec<i8>,
    bias: i32,
    shift: u8,
    threshold: i32,
    score: i32,
    allow: u8,
}

fn cut(k: i64, shift: u8) -> i64 {
    if shift == 0 {
        k
    } else {
        (k << shift) - (1 << (shift - 1)) + k.rem_euclid(2)
    }
}

impl Statement {
    fn air(&self) -> Result<Readout> {
        if self.version != "hallmark/sash-companion/1"
            || self.layer != 11
            || !(1..=TILE).contains(&self.active)
            || !(TILE..=COLS * TILE).contains(&self.weights.len())
            || self.weights.len() % TILE != 0
            || self.bias.unsigned_abs() > 1 << 24
            || self.shift > 12
            || self.allow > 1
            || !(-BOUND..BOUND).contains(&i64::from(self.score))
            || !(-BOUND..BOUND).contains(&i64::from(self.threshold))
        {
            return Err("unsupported statement".into());
        }
        let score = i64::from(self.score);
        let t = cut(i64::from(self.threshold), self.shift);
        let mut lo = cut(score, self.shift).max(1 - BOUND);
        let mut hi = (cut(score + 1, self.shift) - 1).min(BOUND - 1);
        if self.allow == 1 {
            hi = hi.min(t - 1)
        } else {
            lo = lo.max(t)
        }
        if hi < lo {
            return Err("inconsistent score and verdict".into());
        }
        Ok(Readout {
            tiles: self.weights.len() / TILE,
            bias: i64::from(self.bias),
            lo,
            hi,
        })
    }

    fn mix(&self, channel: &mut Blake2sM31Channel) {
        let digest: [u8; 32] = Sha256::digest(serde_json::to_vec(self).unwrap()).into();
        channel.mix_u32s(&digest.map(u32::from));
    }

    fn weight(&self, col: usize, row: usize) -> i64 {
        if row % TILE + 1 == self.active {
            i64::from(self.weights[TILE * col + row / TILE])
        } else {
            0
        }
    }

    fn public_columns(&self) -> Vec<Eval> {
        let mut cols = vec![
            column(|i| (i == 0) as i64),
            column(|i| (i == ROWS - 1) as i64),
        ];
        for j in 0..self.weights.len() / TILE {
            cols.push(column(|i| self.weight(j, i)));
        }
        cols
    }
}

fn column(mut value: impl FnMut(usize) -> i64) -> Eval {
    eval_of(LOG, (0..ROWS).map(|i| m(value(i))).collect())
}

fn id(i: usize) -> PreProcessedColumnId {
    PreProcessedColumnId {
        id: format!("readout_{i}"),
    }
}

#[derive(Clone, Copy)]
struct Readout {
    tiles: usize,
    bias: i64,
    lo: i64,
    hi: i64,
}

fn digits<E: EvalAtRow>(eval: &mut E, n: usize) -> (E::F, E::F) {
    let mut total = E::F::zero();
    let mut top = E::F::zero();
    for i in 0..n {
        let [b] = eval.next_interaction_mask(INTERACTION_TRACE_IDX, [0]);
        eval.add_constraint(b.clone() * (b.clone() - E::F::from(m(1))));
        total += b.clone() * m(1 << i);
        top = b;
    }
    (total, top)
}

impl FrameworkEval for Readout {
    fn log_size(&self) -> u32 {
        LOG
    }
    fn max_constraint_log_degree_bound(&self) -> u32 {
        LOG + 1
    }
    fn evaluate<E: EvalAtRow>(&self, mut eval: E) -> E {
        let first = eval.get_preprocessed_column(id(0));
        let end = eval.get_preprocessed_column(id(1));
        let one = E::F::from(m(1));
        let mut sum = first.clone() * m(self.bias);
        for j in 0..COLS {
            let z = eval.next_trace_mask();
            // Always open the complete boundary tree, even on smaller audit projections.
            if j < self.tiles {
                let w = eval.get_preprocessed_column(id(j + 2));
                let (v, sign) = digits(&mut eval, 18);
                eval.add_constraint(z + E::F::from(m(OFFSET)) - v);
                sum += w * (sign * m(2) - one.clone());
            }
        }
        let [previous, current] = eval.next_interaction_mask(INTERACTION_TRACE_IDX, [-1, 0]);
        eval.add_constraint(current.clone() - (one - first) * previous - sum);
        let (left, _) = digits(&mut eval, SLACK);
        let (right, _) = digits(&mut eval, SLACK);
        eval.add_constraint(end.clone() * (current.clone() - E::F::from(m(self.lo)) - left));
        eval.add_constraint(end * (E::F::from(m(self.hi)) - current - right));
        eval
    }
}

impl Readout {
    fn component(self) -> FrameworkComponent<Self> {
        let ids = (0..self.tiles + 2).map(id).collect::<Vec<_>>();
        let mut loc = TraceLocationAllocator::new_with_preprocessed_columns(&ids);
        FrameworkComponent::new(&mut loc, self, SecureField::zero())
    }

    fn auxiliary(self, s: &Statement, z: &[Vec<i64>]) -> Vec<Eval> {
        let mut aux = Vec::new();
        let mut sums = vec![0; ROWS];
        for (j, col) in z.iter().take(self.tiles).enumerate() {
            for bit in 0..18 {
                aux.push(column(|i| ((col[i] + OFFSET) >> bit) & 1));
            }
            for (i, total) in sums.iter_mut().enumerate() {
                *total += s.weight(j, i) * if col[i] >= 0 { 1 } else { -1 };
            }
        }
        let mut total = self.bias;
        aux.push(column(|i| {
            total += sums[i];
            total
        }));
        // An incorrect claim creates an unsatisfied last-row constraint.
        for value in [total - self.lo, self.hi - total] {
            for bit in 0..SLACK {
                aux.push(column(
                    |i| if i == ROWS - 1 { (value >> bit) & 1 } else { 0 },
                ));
            }
        }
        aux
    }
}

fn boundary(path: &str) -> Result<Vec<Vec<i64>>> {
    let raw = read(path, ROWS * COLS * 2)?;
    if raw.len() != ROWS * COLS * 2 {
        return Err("wrong tensor shape".into());
    }
    let mut cols = vec![vec![0; ROWS]; COLS];
    for (q, bytes) in raw.chunks_exact(2).enumerate() {
        let pat = u16::from_le_bytes([bytes[0], bytes[1]]);
        if is_odd_pattern(pat) {
            return Err("exceptional BF16".into());
        }
        let (sm, e) = split(pat);
        let t = q / (COLS * TILE);
        let c = q % (COLS * TILE);
        cols[c / TILE][(c % TILE) * TILE + t] = 512 * sm + i64::from(e);
    }
    Ok(cols)
}

fn tree(z: &[Vec<i64>]) -> Vec<Eval> {
    z.iter().map(|col| column(|i| col[i])).collect()
}

fn check_proof(p: &Proof, air: Readout) -> Result<()> {
    let canonical = |v: &SecureField| v.to_m31_array().iter().all(|x| x.0 < P);
    let fri = &p.fri_proof;
    let sizes = [air.tiles + 2, 0, COLS, air.tiles * 18 + 1 + 2 * SLACK, 8];
    if serde_json::to_vec(&p.config)? != serde_json::to_vec(&pcs_config())?
        || p.commitments.len() != 5
        || p.decommitments.len() != 5
        || p.queried_values.len() != 5
        || p.sampled_values.len() != 5
        || p.sampled_values
            .iter()
            .zip(sizes)
            .any(|(columns, n)| columns.len() != n)
        || p.sampled_values
            .iter()
            .flatten()
            .flatten()
            .any(|v| !canonical(v))
        || p.queried_values.iter().flatten().any(|x| x.0 >= P)
        || p.decommitments
            .iter()
            .any(|d| d.column_witness.iter().any(|x| x.0 >= P))
        || std::iter::once(&fri.first_layer)
            .chain(&fri.inner_layers)
            .any(|l| {
                l.fri_witness.iter().any(|v| !canonical(v))
                    || l.decommitment.column_witness.iter().any(|x| x.0 >= P)
            })
        || fri.last_layer_poly.iter().any(|v| !canonical(v))
    {
        return Err("noncanonical or unsupported proof".into());
    }
    Ok(())
}

fn read(path: &str, limit: usize) -> Result<Vec<u8>> {
    let mut data = Vec::new();
    std::fs::File::open(path)?
        .take(limit as u64 + 1)
        .read_to_end(&mut data)?;
    if data.len() > limit {
        return Err("oversized input".into());
    }
    Ok(data)
}

fn main() -> Result<()> {
    rayon::ThreadPoolBuilder::new()
        .num_threads(4)
        .build_global()?;
    let args: Vec<_> = std::env::args().collect();
    let tw = twiddles(LOG);
    let mut session = Session::new(&tw);
    if args.len() == 3 && args[1] == "commit" {
        session.commit(tree(&boundary(&args[2])?));
        println!("{}", serde_json::to_string(&session.cs.roots()[0].0)?);
        return Ok(());
    }
    if args.len() < 4 {
        return Err("expected mode, statement, proof".into());
    }
    let s: Statement = serde_json::from_slice(&read(&args[2], 16384)?)?;
    let air = s.air()?;
    let component = air.component();
    s.mix(&mut session.channel);
    session.commit(s.public_columns());
    session.commit_model_empty();
    match (args[1].as_str(), args.len()) {
        ("prove", 5) => {
            let started = Instant::now();
            let z = boundary(&args[4])?;
            let base = tree(&z);
            let aux = air.auxiliary(&s, &z);
            let witness = started.elapsed().as_secs_f64();
            let proving = Instant::now();
            session.commit(base);
            if session.cs.roots()[2].0 != s.root {
                return Err("wrong residual opening".into());
            }
            session.commit(aux);
            let (proof, _) = session.prove_raw(&[&component]);
            let data = serde_json::to_vec(&proof?)?;
            let seconds = proving.elapsed().as_secs_f64();
            std::fs::File::create_new(&args[3])?.write_all(&data)?;
            println!(
                "{}",
                serde_json::json!({"witness_seconds":witness,"prove_and_encode_seconds":seconds,"bytes":data.len()})
            );
        }
        ("verify", 4) => {
            let raw = read(&args[3], 16 << 20)?;
            let p: Proof = serde_json::from_slice(&raw)?;
            if serde_json::to_vec(&p)? != raw {
                return Err("noncanonical proof encoding".into());
            }
            check_proof(&p, air)?;
            if p.commitments[..2] != session.cs.roots()[..] || p.commitments[2].0 != s.root {
                return Err("commitment mismatch".into());
            }
            let cfg = pcs_config();
            let mut channel = Blake2sM31Channel::default();
            cfg.mix_into(&mut channel);
            s.mix(&mut channel);
            let mut vcs = CommitmentSchemeVerifier::<Blake2sM31MerkleChannel>::new(cfg);
            for (i, n) in [air.tiles + 2, 0, COLS, air.tiles * 18 + 1 + 2 * SLACK]
                .into_iter()
                .enumerate()
            {
                vcs.commit(p.commitments[i], &vec![LOG; n], &mut channel);
            }
            verify(&[&component], &mut channel, &mut vcs, p).map_err(|e| format!("{e:?}"))?;
            println!("ACCEPT");
        }
        _ => return Err("invalid invocation".into()),
    }
    Ok(())
}
