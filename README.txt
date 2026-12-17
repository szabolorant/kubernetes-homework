FAULT TOLERANCE - EXPLANATION (task 7.3)

What is the role of a Deployment?
  It describes the desired state of an application: image, replica count,
  resources and update strategy. It creates and manages ReplicaSets, and performs
  rolling updates and rollbacks by shifting Pods from the old ReplicaSet to the
  new one.

What is the role of a ReplicaSet?
  It keeps a given number of identical Pods running. It continuously compares the
  actual number of matching Pods with the desired number, and creates or deletes
  Pods to remove the difference.

What is the role of a Service?
  It gives a stable DNS name and virtual IP address to a changing set of Pods. It
  selects the Pods by label and distributes new connections among those that are
  ready.

Why does deleting a Pod not permanently break the application?
  The ReplicaSet notices the missing Pod and starts a replacement. The deleted Pod
  is removed from the Service endpoints and the new one is added when its
  readiness probe succeeds. The other Python replica keeps serving requests in the
  meantime. Nginx has a single replica, so the frontend is unavailable for a few
  seconds until its replacement is ready. The Pods store no state, so no data is
  lost.

What happens to the HPA replica count when a Python Pod is deleted?
  Nothing: the HPA sets the desired count on the Deployment, and deleting a Pod
  does not change that value. The ReplicaSet restores the missing Pod. The HPA
  changes the count only if the measured CPU utilization calls for it, and always
  keeps it between 2 and 5.
